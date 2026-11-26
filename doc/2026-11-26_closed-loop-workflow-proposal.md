# Proposed 3-Plugin Closed-Loop Workflow (`eagle6-workflow`)

*Date: 2026-11-26*

## Overview

The goal of the closed-loop workflow is to move beyond proxy placement metrics (MST wirelength, airwire crossings, congestion) and rank placement candidates by **actual FreeRouting completion + CadSoft EAGLE v6.6.0 DRC compliance**, while never mutating the user's original `.brd`/`.sch` files.

It orchestrates three decoupled sibling plugins:
- **`eagle6-mcp`** (`v0.2.0-phase2`): Read-only XML/DRU inspection, sch/brd consistency, headless EAGLE v6.6.0 staged `.scr` dry-run validation (`validate_edit_script`), DRC/ERC, and board rendering.
- **`eagle6-placer`** (`v0.3.0-phase3`): Read-only placement audit (`audit_placement`), local polish (`polish_board`), and coarse-to-fine placement (`place_board`) with multi-seed candidate generation (`candidates=K`, `keep_all_candidates=True`).
- **`eagle6-freerouting`** (`v0.2.0-phase2`): Automated DRU advisor (`suggest_board_dru`), Specctra DSN/SES bridge, and headless FreeRouting v2.5.0 autorouting (`route_board`) with cost profiles (`default`, `low-via`, `dense-smd`, `2layer-hv`).

```mermaid
flowchart LR
    A["Original .brd (Read-Only)"] --> B["Stage 0: Baseline Audit & Control Route"]
    A --> C["Stage 1: eagle6-placer<br/>K candidates (.scr + manifest)"]
    C --> D["Stage 2: eagle6-mcp<br/>Staged apply + Placement DRC gate"]
    D --> E["Stage 3: eagle6-freerouting<br/>route_board on each staged .brd"]
    E --> F["Stage 4: eagle6-mcp<br/>Post-route DRC + Render + Rank"]
    F --> G["Stage 5: Winning .scr bundle<br/>for EAGLE GUI (Undo-safe)"]
```

---

## Stage-by-Stage Breakdown

### Stage 0 — Baseline & Control Run (`eagle6-mcp` + `eagle6-placer` + `eagle6-freerouting`)
- Run `check_sch_brd_consistency`, `get_board_summary`, `get_design_rules` (`eagle6-mcp`), and `audit_placement` (`eagle6-placer`) to confirm locked anchors (`locked="yes"`) and routed-copper guard status.
- Run `route_board` (`eagle6-freerouting`) + `validate_edit_script` (`eagle6-mcp`) on the **unmodified original placement** to capture the control baseline (unrouted airwires, DRC errors, via count, trace length, route time).

### Stage 1 — Multi-Seed Candidate Generation (`eagle6-placer`)
- Run `polish_board` (for already-placed boards) or `place_board` (for unplaced/scattered boards) with `candidates=K` (e.g., `3`–`5`), `keep_all_candidates=True`, `preview=True`, and optional `proximity_groups` / `allow_mirror`.
- Produces `candidates_manifest.json` and `candidates/cand_01..K.scr`.

### Stage 2 — Staged Application & Placement DRC Gate (`eagle6-mcp`)
- Apply each `cand_i.scr` to an isolated staged copy of `.brd` (+ sibling `.sch`) via headless EAGLE v6.6.0 and verify `success=True`, `0` new placement DRC errors, and intact sch/brd consistency.
- Disqualify any candidate that fails the placement gate before spending FreeRouting time on it.

### Stage 3 — Autorouting Benchmark (`eagle6-freerouting`)
- Optionally run `suggest_board_dru` once for fine-pitch/BGA boards.
- Run `route_board` against each surviving candidate's **staged `.brd`** (testing one or more profiles such as `default`, `low-via`, `dense-smd`), collecting `unrouted_airwires`, `via_count`, `total_trace_length_mm`, `routed_segments`, and wall-clock time from `<stem>_report.json`.

### Stage 4 — Post-Route DRC & Composite Ranking (`eagle6-mcp`)
- Apply each candidate's `<stem>_routed.scr` onto its staged placed `.brd` via `validate_edit_script` + `run_drc(render_overlay=True)` + `render_board`.
- Rank candidates lexicographically (hard gates first, then quality):
  1. **0 unrouted airwires** (100% completion)
  2. **0 new EAGLE v6.6.0 DRC errors** (strict pass)
  3. **Fewest vias** (reliability & fab cost)
  4. **Shortest total routed trace length**
  5. **Tie-breaker:** lowest placer proxy cost / smallest displacement

### Stage 5 — Deliverable for EAGLE GUI
- Emit a comparison table (Control Baseline vs. Candidate 1..K), side-by-side renders, and the winning pair of scripts (`<winner>_place.scr` followed by `<winner>_route.scr`, or a single chained `.scr`) for the user to apply inside EAGLE GUI with full Undo support.

---

## Technical Seam to Address First

In `EAGLE-6-MCP/src/eagle6_mcp/scripts/script_validator.py`, `eagle6-mcp`'s `validate_edit_script` currently runs inside `with tempfile.TemporaryDirectory(...)` and **deletes the staged `.brd` on return**. However, `eagle6-freerouting`'s `route_board` needs a staged `.brd` file on disk that has the candidate placement already applied.

Two clean ways to bridge this without violating any safety invariants:
- **Option A (Recommended — tiny `eagle6-mcp` enhancement):** Add an optional `keep_staged: bool = False` flag to `validate_edit_script` so that when enabled, it keeps the isolated staged directory under `staging_root` and returns `staged_brd_path` (and `staged_dir`). That keeps 100% of EAGLE CLI execution encapsulated inside `eagle6-mcp` and lets all 3 MCP servers chain purely via file paths.
- **Option B (Zero changes to existing plugins):** Have `eagle6-workflow` manage its own isolated `runs/<experiment>/cand_i/` copies and invoke headless `eagle -C "SET CONFIRM YES; SCRIPT '...'; WRITE; QUIT"` to materialize the staged `.brd` before calling `eagle6-freerouting` and `eagle6-mcp`.

---

## Evaluation Project Structure & Design

To evaluate whether the closed loop pays off cleanly and reproducibly:

1. **Test Board Matrix (`boards/` — read-only inputs):**
   - **Case 1 (Local Polish, 2-layer):** `prpp-mcu.brd` (`50×35 mm`, 41 parts, 7 locked, pour-net vias; baseline polish walkthrough in `../eagle6-placer/doc/walkthroughs/2026-11-25_prpp-mcu-polish.md`).
   - **Case 2 (Fresh Coarse-to-Fine Placement):** `unplaced_fresh.brd` (tests `place_board` from off-board parts → `route_board`).
   - **Case 3 (Dense / 4-layer or Fine-Pitch, optional):** A real board from `~/hdw/` (e.g., an inner-plane or dense SMD design) to stress-test `suggest_board_dru`, `allow_mirror`, and `dense-smd` / `low-via` profiles.
2. **Experiment Matrix (`experiments.yaml` or JSON):**
   - Vary `candidates` (`K = 3, 5`), `mode` (`polish` vs `place`), `allow_mirror` (`False` vs `True`), `proximity_groups`, and FreeRouting `profile` (`default`, `low-via`, `dense-smd`).
3. **Evaluation Harness (Agent-Driven or Reproducible CLI Runner):**
   - Can be exercised **interactively via Antigravity** (agent orchestrating the 3 MCP servers directly) *and/or* via a small Python harness in `src/` that runs the exact same pipeline reproducibly for batch benchmarking and logs `results.json` + Markdown summary reports + PNG renders per run.
4. **Questions the Evaluation Should Answer:**
   - **Proxy vs. Reality Correlation:** Does Candidate #1 (lowest placer proxy cost) actually produce the best FreeRouting result, or does Candidate #2/#3 win on vias/completion/DRC?
   - **Baseline Lift:** How much do unrouted airwires, via count, trace length, and routing time improve over routing the unmodified board?
   - **Cost/Benefit of `K`:** What is the wall-clock time per candidate vs. diminishing returns beyond `K = 3` or `K = 5`?
   - **Weight Tuning Feedback:** If placer rank and router rank diverge, which cost weights (`crossing_weight`, `congestion_weight`, `pour_net_weight`, `displacement_weight`) should be tuned in `eagle6-placer`?

---

## Suggested Next Steps

1. **Decide on the Stage 2 → Stage 3 staging seam:** Implement Option A (`keep_staged=True` in `eagle6-mcp`'s `validate_edit_script`) or use Option B (self-contained isolated staging in `eagle6-workflow`).
2. **Run a 3-candidate live proof-of-concept** on `prpp-mcu.brd` (Control Baseline + 3 `polish_board` candidates → staged apply → `route_board` → post-route DRC + ranking).
3. **Build the reproducible evaluation harness & experiment matrix** in `src/` once the live trial validates the schema and metrics.
