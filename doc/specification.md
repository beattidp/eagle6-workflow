# `eagle6-workflow` Technical Specification (Preliminary)

*Status: Preliminary (`v0.2.0-harness`) — Last Updated: 2026-11-26*

## 1. Purpose & Scope
`eagle6-workflow` is a Linux orchestration and benchmarking harness for closed-loop PCB layout on **CadSoft EAGLE v6.6.0**. It evaluates multi-seed component placement candidates produced by `eagle6-placer` against actual FreeRouting v2.5.0 autorouting outcomes (`eagle6-freerouting`) and CadSoft EAGLE v6.6.0 DRC/routing analysis (`eagle6-mcp`).

### Design Goals
1. **Strict Repository Decoupling:** `eagle6-workflow` does not import sibling Python packages directly; all cross-plugin calls execute over subprocess JSON boundaries targeting each sibling's own `pyenv` virtual environment.
2. **Zero Source Mutation:** User and fixture `.brd`/`.sch` files are strictly read-only inputs.
3. **Script-First Deliverables:** Winning layouts are delivered as paired EAGLE `.scr` scripts (`placement.scr` + `routed.scr`) for Undo-safe GUI execution.
4. **Reproducible Experimentation:** Declarative YAML experiment suites (`configs/experiments.yaml`) produce deterministic `results.json` and `summary.md` artifacts.

---

## 2. System Architecture

### 2.1 Module Inventory (`src/eagle6_workflow/`)
| Module | Responsibility |
| --- | --- |
| `models.py` | Domain dataclasses (`ToolchainConfig`, `ExperimentSpec`, `PlacementCandidate`, `CandidateOutcome`, `ExperimentResult`). |
| `adapters.py` | `Protocol` ports (`PlacerPort`, `EagleMcpPort`, `FreeroutingPort`) and subprocess JSON implementations (`SubprocessPlacerAdapter`, `SubprocessEagleMcpAdapter`, `SubprocessFreeroutingAdapter`). |
| `ranking.py` | `CandidateRanker` — deterministic lexicographical sort and winner selection. |
| `pipeline.py` | `ClosedLoopPipeline` — end-to-end Stages 0–5 orchestration. |
| `reporting.py` | `ReportWriter` — `results.json` and Markdown `summary.md` generation. |
| `cli.py` / `__main__.py` | YAML loader (`load_experiments_yaml`) and `eagle6-workflow run` CLI. |

### 2.2 Toolchain Discovery (`ToolchainConfig`)
Default executable paths resolve relative to `Path.home()` (no hardcoded usernames) and can be overridden via environment variables:

| Environment Variable | Default Path |
| --- | --- |
| `EAGLE6_PLACER_BIN` | `~/.pyenv/versions/eagle6-placer/bin/eagle6-placer` |
| `EAGLE6_FREEROUTING_BIN` | `~/.pyenv/versions/eagle6-freerouting/bin/eagle6-freerouting` |
| `EAGLE6_MCP_PYTHON` | `~/.pyenv/versions/eagle6-mcp/bin/python` |

---

## 3. Pipeline Stage Contracts (Stages 0–5)

### Stage 0 — Pre-Flight, Pour-Net Detection & DRU Resolution
- **Pour-Net Detection:** `EagleMcpPort.get_pour_nets(board_path)` inspects parsed EAGLE `<signal>` elements and returns every signal name owning at least one `<polygon>` copper pour (e.g., `["GND", "VMOT"]`). This allows Stage 4 to separate true unrouted signal airwires from copper-pour airwires.
- **DRU Resolution (`dru_mode`):**
  - `suggest`: invokes `eagle6-freerouting suggest-dru <board> -o <run_dir>/<stem>_suggested.dru --json`.
  - `file`: uses the caller-supplied external `.dru` file (e.g., `oshpark-2layer.dru`).
  - `embedded`: passes `dru_path=None`, using the board's embedded `<designrules>`.
- **Optional Control Baseline (`run_baseline: true`):** Routes and DRC-evaluates the unmodified source `.brd` into `routing/baseline/` for baseline lift comparison.

### Stage 1 — Multi-Seed Candidate Generation (`eagle6-placer`)
- Invokes `eagle6-placer <place|polish> <board> --output-dir <run_dir>/placement --candidates K --seed S --steps N --keep-all-candidates --preview` plus any configured mirroring, proximity groups, or cost weight overrides.
- Parses `<run_dir>/placement/candidates_manifest.json` into `list[PlacementCandidate]`.

### Stage 2 — Staged Placement Application & Placement DRC Gate (`eagle6-mcp`)
- For each candidate, invokes `ScriptValidator.validate(project_path=board_path, script_content=cand_scr, run_checks=True, keep_staged=True)`.
- **Gate Condition:** Candidate survives only if `success == True`, `staged_brd_path` is returned, and `drc_delta.errors_after - drc_delta.errors_before <= 0`.
- Disqualified candidates are recorded in `results.json` / `summary.md` and skip Stage 3 to save FreeRouting time.

### Stage 3 — Isolated Autorouting (`eagle6-freerouting`)
- For each surviving candidate, creates an isolated directory `<run_dir>/routing/<label>/` so `<stem>.dsn`, `<stem>.ses`, and `<stem>_report.json` never collide across candidates.
- Invokes `eagle6-freerouting route <staged_placed_brd> -o <route_scr> [--dru ...] [--profile ...] --max-passes P --timeout T --json`.
- Captures `violation_count`, `unrouted_count`, `elapsed_s`, and `scr_path`.

### Stage 4 — Post-Route EAGLE DRC & Routing Metrics (`eagle6-mcp`)
- Applies the routed `.scr` onto `staged_placed_brd` via `ScriptValidator.validate(..., script_content="SCRIPT '<routed_scr>';\n", run_checks=False, keep_staged=True)` to materialize `staged_routed_brd`.
- Runs `ErcDrcAnalyzer.run_drc(staged_routed_brd, override_dru=dru_used)` to count hard DRC errors (`error_count`) and board-edge clearance warnings (`code == "DRC_COPPER_DIMENSION"`).
- Runs `BoardAnalyzer(brd).routing_status(unrouted_only=False)` to compute:
  - `non_pour_unrouted_count` & `non_pour_unrouted_signals` (airwires on signals NOT in `pour_nets`)
  - `pour_airwire_count` & `pour_airwire_breakdown` (airwires on signals IN `pour_nets`)
  - `total_vias` and `total_routed_length_mm`

### Stage 5 — Lexicographical Ranking, Render & Report Export
- Ranks all candidates using `CandidateRanker.rank()`.
- Renders the winning `staged_routed_brd` (`all_copper`, 200 DPI PNG) into `<run_dir>/<winner.label>_routed_all_copper.png` when `render_winner=True`.
- Writes `<run_dir>/results.json` and `<run_dir>/summary.md`.

---

## 4. Lexicographical Ranking Specification (`CandidateRanker`)

Candidates are sorted ascending by the following 10-tuple (hard gates first, then routing quality, then proxy tie-breaker):

| Priority | Metric | Rationale |
| :---: | --- | --- |
| 1 | `0 if placement_gate_passed else 1` | Disqualifies invalid or DRC-regressing placements. |
| 2 | `0 if route_succeeded else 1` | Disqualifies FreeRouting crashes/timeouts or failed `.scr` apply. |
| 3 | `drc_error_count` | Zero EAGLE v6.6.0 DRC errors is mandatory. |
| 4 | `freerouting_violations` | Zero FreeRouting clearance/routing violations. |
| 5 | `non_pour_unrouted_count` | 100% completion on all non-pour signal nets. |
| 6 | `drc_edge_warning_count` | Zero board-edge copper clearance warnings (`DRC_COPPER_DIMENSION`). |
| 7 | `pour_airwire_count` | Fewest remaining polygon-pour airwires (`GND`, power pours). |
| 8 | `total_vias` | Fewer vias reduce fab cost, drill wear, and signal discontinuities. |
| 9 | `round(total_routed_length_mm, 3)` | Shorter total copper length improves signal integrity and congestion. |
| 10 | `round(placer_total_cost, 4)` | Final tie-breaker favoring lowest `eagle6-placer` proxy cost. |

---

## 5. Experiment YAML Schema (`configs/experiments.yaml`)

```yaml
defaults:                # Optional mapping merged into every experiment entry
  candidates: 3
  seed: 42
  steps: 5000
  max_passes: 15
  timeout_s: 120.0
  render_winner: true
  output_root: ../runs

experiments:
  - name: <unique_run_id>           # required; output written to <output_root>/<name>/
    board_path: <path/to/board.brd> # required; relative to YAML file or absolute/~
    mode: place | polish            # default: place
    candidates: 3                   # integer >= 1
    seed: 42                        # base PRNG seed
    steps: 5000                     # SA iterations per candidate
    allow_mirror: false             # allow Top<->Bottom mirroring for unlocked SMDs
    allow_mirror_specs: null        # optional list of part specs (e.g. ["{C1..C12}"])
    restrict_mirror_specs: null     # optional list of excluded part specs
    proximity_groups: null          # optional list of part lists (e.g. [["U1", "C1", "C2"]])
    dru_mode: suggest | file | embedded
    dru_path: null                  # required when dru_mode == "file"
    profile: null                   # optional FreeRouting profile: default|low-via|dense-smd|2layer-hv
    max_passes: 15
    timeout_s: 120.0
    run_baseline: false             # also route unmodified source board as control
    render_winner: true             # render 200 DPI all_copper PNG for winner
    # Optional placer weight overrides (omit to use eagle6-placer defaults):
    displacement_weight: null
    crossing_weight: null
    congestion_weight: null
    pour_net_weight: null
```

---

## 6. Output Directory Contract
```text
runs/<experiment_name>/
├── <board_stem>_suggested.dru           # when dru_mode == "suggest"
├── placement/
│   ├── candidates_manifest.json
│   ├── <board_stem>_placed.scr
│   ├── <board_stem>_preview.svg/.png
│   └── candidates/
│       └── <board_stem>_cand01_seed42.scr / .json
├── routing/
│   ├── baseline/                        # when run_baseline == true
│   ├── cand01_seed42/                   # isolated .dsn, .ses, _routed.scr, _report.json
│   └── ...
├── <winner_label>_routed_all_copper.png # when render_winner == true
├── results.json
└── summary.md
```

---

## 7. Known Limitations & Planned Evolution
- **Parallel Candidate Routing:** Currently candidates route sequentially to keep resource usage predictable; optional `max_workers` subprocess parallelism is planned for multi-core batch sweeps.
- **Net-Class Wide Traces:** Combining standard 6 mil minimum DRU rules with wider `10 mil` (`0.25 mm`) default signal net-class widths (with 6 mil fine-pitch neck-down) will be evaluated in future `eagle6-freerouting` + `eagle6-workflow` iterations.
- **Staged Copy Cleanup:** Retained staged copies under `/tmp/eagle6-mcp-staging/` are kept for inspection; an optional `--cleanup-staged` flag is planned for large batch sweeps.
