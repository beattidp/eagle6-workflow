# Feature 01 — Closed-Loop PCB Workflow Orchestration Harness (`eagle6-workflow`)

*Implemented: 2026-11-26*

## Architecture Overview
`eagle6-workflow` orchestrates the three decoupled CadSoft EAGLE v6.6.0 sibling plugins (`eagle6-placer`, `eagle6-mcp`, `eagle6-freerouting`) via subprocess JSON adapters without coupling virtual environments or ever mutating source `.brd`/`.sch` files.

### Module Structure (`src/eagle6_workflow/`)
- **`models.py`**: Dataclasses for `ToolchainConfig`, `ExperimentSpec`, `PlacementCandidate`, `CandidateOutcome`, and `ExperimentResult`. Defaults sibling plugin executables to `Path.home() / ".pyenv/versions/<env>/bin/..."` (overridable via `EAGLE6_PLACER_BIN`, `EAGLE6_FREEROUTING_BIN`, `EAGLE6_MCP_PYTHON`).
- **`adapters.py`**: Protocol interfaces (`PlacerPort`, `EagleMcpPort`, `FreeroutingPort`) and decoupled subprocess implementations (`SubprocessPlacerAdapter`, `SubprocessEagleMcpAdapter`, `SubprocessFreeroutingAdapter`).
- **`ranking.py`**: `CandidateRanker` implementing deterministic lexicographical ranking (hard gates first, then quality):
  1. Placement DRC gate passed (`0` new placement DRC errors)
  2. FreeRouting completed cleanly
  3. Fewest EAGLE v6.6.0 post-route DRC errors
  4. Fewest FreeRouting violations
  5. Fewest **non-pour** unrouted signal airwires (copper-pour nets such as `GND`/`VMOT` are auto-detected from board `<polygon>` elements and separated from signal airwires)
  6. Fewest board-edge clearance warnings (`DRC_COPPER_DIMENSION`)
  7. Fewest remaining copper-pour net airwires
  8. Fewest total vias
  9. Shortest total routed copper length (mm)
  10. Tie-breaker: lowest `eagle6-placer` proxy cost
- **`pipeline.py`**: `ClosedLoopPipeline` executing Stages 0–5, isolating each candidate's FreeRouting outputs into `routing/<label>/`, chaining placement → routing via `eagle6-mcp`'s `ScriptValidator.validate(..., keep_staged=True)`, and rendering the winning copper layout.
- **`reporting.py`**: `ReportWriter` emitting `results.json` and `summary.md` (comparison table + ready-to-run EAGLE GUI `SCRIPT` commands).
- **`cli.py` / `__main__.py`**: YAML experiment runner (`eagle6-workflow run configs/experiments.yaml`).

## CLI Usage
```bash
# Validate YAML config and print resolved experiments
eagle6-workflow run configs/experiments.yaml --dry-run

# Run a single named experiment
eagle6-workflow run configs/experiments.yaml -e prpp_scattered_suggest_dru

# Run the entire experiment suite
eagle6-workflow run configs/experiments.yaml
```

## Verification
- Unit tests in `tests/test_pipeline_and_ranking.py` (**4/4 passed**): spec validation, lexicographical ranking (reproducing the `prpp-mcu_scattered` Placer #3 win), full Stages 0–5 pipeline with mock adapters (including placement DRC gate disqualification and report generation), and YAML CLI dry-run.
- Live subprocess adapter smoke test verified against `prpp-mcu_scattered.brd`: `SubprocessEagleMcpAdapter.get_pour_nets()` → `['GND', 'VMOT']`, `SubprocessFreeroutingAdapter.suggest_dru()` → `standard-6mil` (`0.1524 mm` trace/space, `0.254 mm` drill, limiting package `HTSSOP-28`).
