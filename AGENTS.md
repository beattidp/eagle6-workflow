# AGENTS.md — `eagle6-workflow`

## Project Overview
`eagle6-workflow` is a standalone Linux evaluation and orchestration workspace for the **3-plugin CadSoft EAGLE v6.6.0 closed-loop PCB layout workflow**, chaining:
1. **`eagle6-mcp`** (`../EAGLE-6-MCP`, `v0.2.0-phase2`) — read-only XML/DRU inspection, sch/brd consistency, headless EAGLE v6.6.0 staged `.scr` dry-run validation (`validate_edit_script`), DRC/ERC, and board rendering.
2. **`eagle6-placer`** (`../eagle6-placer`, `v0.3.0-phase3`) — unlocked component placement auditing (`audit_placement`), local polish (`polish_board`), and coarse-to-fine placement (`place_board`) with multi-seed candidate generation.
3. **`eagle6-freerouting`** (`../eagle6-freerouting`, `v0.2.0-phase2`) — automated DRU advisor (`suggest_board_dru`), Specctra DSN/SES bridge, and headless FreeRouting v2.5.0 autorouting (`route_board`).

The goal is to exercise, benchmark, and refine closed-loop placement-to-routing ranking (and feed empirical insights back into the sibling plugins) while keeping all three sibling repositories strictly decoupled.

## Core Safety Invariants
1. **Read-Only Source Boards:** Never directly mutate user or fixture `.brd` or `.sch` XML files on disk. Direct XML mutation risks breaking CadSoft EAGLE v6 forward/back-annotation.
2. **Script-First Output:** All final board modifications must be delivered as human-reviewable EAGLE `.scr` scripts (placement `.scr` + routing `.scr`) so the user can execute them inside CadSoft EAGLE v6.6.0 GUI with full Undo support.
3. **Isolated Staging Only:** Any intermediate `.brd` copies materialized during closed-loop candidate evaluation (between Stage 2 placement apply and Stage 3 FreeRouting) must live in dedicated ephemeral/run staging directories (never overwriting source inputs) and must be paired with any sibling `.sch` when EAGLE executes scripts.
4. **Locked Parts Are Sacred:** Components with `locked="yes"` must never be moved, rotated, or mirrored under any circumstance.
5. **Routed Copper Guard:** Respect `eagle6-placer`'s routed-copper guard by default; do not force `--allow-routed` on unlocked components with routed signal traces unless explicitly intended for rip-up and re-route.
6. **EAGLE v6.6.0 `.dru` Compliance:** Any generated `.dru` file must use strictly EAGLE v6.6.0-compliant `description[en]` syntax with zero `#` comment lines.
7. **Staged DRC Gate:** Every winning placement + routing `.scr` pair must pass `eagle6-mcp`'s `validate_edit_script` + `run_drc` on a staged copy before recommending GUI execution.

## Available MCP Tools Across the 3 Sibling Plugins
- **`eagle6-mcp`:** `check_sch_brd_consistency`, `get_board_summary`, `get_board_placement`, `get_board_routing_status`, `get_design_rules`, `validate_edit_script`, `run_drc`, `render_board`, `render_drc_region`, `save_edit_script`.
- **`eagle6-placer`:** `audit_placement`, `polish_board`, `place_board`.
- **`eagle6-freerouting`:** `suggest_board_dru`, `export_board_dsn`, `route_board`, `convert_ses_to_scr`.

## Platform & Development Conventions
- **OS:** Linux (avoid hardcoding user-specific home paths in source code or public docs; use `Path.home()` in code and `<username>` in docs).
- **Python Environment:** Managed via `pyenv` virtualenv named `eagle6-workflow` (see `.python-version`). Keep `requirements.txt` updated with `>=` constraints.
- **Repository Layout:**
  - `src/`: Modular, object-oriented Python orchestration/benchmarking code (when implemented).
  - `tests/`: `pytest` unit and regression tests.
  - `doc/`: Proposals, specifications, dated plans (`doc/plans/YYYY-MM-DD_*.md`), numbered feature docs (`doc/features/01_*.md`), dated walkthroughs (`doc/walkthroughs/YYYY-MM-DD_*.md` with images in `doc/walkthroughs/img/`), and dated worklogs (`doc/worklogs/YYYY-MM-DD_*.md`).
- **Rule:** Never place source code or design-specific documentation in the project root directory (see `.agents/rules/design-docs.md`).
- **User Boards & Fixtures:** Do not commit private or user-provided `.brd`/`.sch` files unless explicitly authorized; keep run outputs/staging directories ignored in `.gitignore`.

## Session State Stack (Push / Pop)
- `STATE.md` in the project root tracks the current goal, completed work, blockers, exact next step, and active files.
- At session start, follow `.agents/skills/resume-session/SKILL.md`.
- At session end, follow `.agents/skills/session-handoff/SKILL.md`.
- When pivoting to a self-contained sub-task in a dedicated top-level folder, create `<folder>/STATE.md` rather than overwriting root `STATE.md`, and remove/archive it when returning.
