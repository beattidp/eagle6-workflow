# Project State & Session Handoff
*Last Updated: 2026-11-26 17:45 MST (-07:00)*

## 🎯 Current Goal
- Run live closed-loop benchmark sweeps with the new `eagle6-workflow` harness (`configs/experiments.yaml`) to compare `allow_mirror=False` vs `True`, `suggest-dru` (`standard-6mil`) vs `oshpark-2layer.dru`, and `polish` vs unmodified baseline on `prpp-mcu.brd`.

## ✅ Completed Recently
- Implemented the modular Python closed-loop harness in `src/eagle6_workflow/` (`models.py`, `ranking.py`, `adapters.py`, `pipeline.py`, `reporting.py`, `cli.py`) + `pyproject.toml`, `configs/experiments.yaml`, and `tests/test_pipeline_and_ranking.py` (4/4 unit tests passing + live subprocess adapter smoke test verified).
- Documented harness architecture and CLI usage in `doc/features/01_closed_loop_harness.md`.
- Applied empirical fixes upstream in `../EAGLE-6-MCP` (`keep_staged=True`, commit `3374c7a`, 23/23 passing) and `../eagle6-freerouting` (rotated SMD pad extents + OSHPark 10 mil drill tiers + `CHANGE WIDTH` grouping, commit `290bb9c`, 62/62 passing).
- Completed initial 3-candidate PoC & OSHPark DRU sweep on `prpp-mcu_scattered.brd` (`doc/walkthroughs/2026-11-26_prpp-mcu-scattered-closed-loop-poc.md`).

## 🚧 In Progress / Blockers
- None. All 3 sibling repos and `eagle6-workflow` are tested and clean.

## ⏭️ Exact Next Step
1. Run a live benchmark experiment via the new harness CLI, e.g.:
   `eagle6-workflow run configs/experiments.yaml -e prpp_scattered_suggest_dru -e prpp_scattered_mirror_smd`
2. Inspect the generated `runs/<exp>/summary.md`, `results.json`, and winner copper renders to evaluate whether `allow_mirror=True` or `standard-6mil` achieves 100% completion (0 non-pour airwires) with 10 mil drills.

## 📂 Active Files (Do Not Scan Outside These First)
- `STATE.md`
- `AGENTS.md`
- `configs/experiments.yaml`
- `doc/features/01_closed_loop_harness.md`
- `src/eagle6_workflow/pipeline.py`
- `src/eagle6_workflow/ranking.py`
