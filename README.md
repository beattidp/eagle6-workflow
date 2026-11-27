# `eagle6-workflow`

Closed-loop PCB layout orchestration and benchmarking harness for **CadSoft EAGLE v6.6.0** on Linux.

`eagle6-workflow` chains three strictly decoupled sibling plugins so component placement candidates are ranked by **actual FreeRouting autorouting completion and official EAGLE v6.6.0 DRC compliance** rather than wirelength proxy metrics alone — while never mutating source `.brd` or `.sch` files.

```mermaid
flowchart LR
    A["Original .brd (Read-Only)"] --> B["Stage 0: Pour-Net & DRU Setup"]
    A --> C["Stage 1: eagle6-placer<br/>K multi-seed candidates (.scr)"]
    C --> D["Stage 2: eagle6-mcp<br/>Staged apply + Placement DRC gate"]
    D --> E["Stage 3: eagle6-freerouting<br/>Isolated route_board per candidate"]
    E --> F["Stage 4: eagle6-mcp<br/>Post-route DRC + Routing metrics"]
    F --> G["Stage 5: Lexicographical Rank<br/>summary.md + winning .scr bundle"]
```

## Sibling Plugins Orchestrated
1. **`eagle6-placer`** (`../eagle6-placer`) — Read-only placement audit, local polish (`polish`), and coarse-to-fine placement (`place`) with multi-seed candidate generation (`--candidates K --keep-all-candidates`).
2. **`eagle6-mcp`** (`../EAGLE-6-MCP`) — Read-only XML/DRU analysis, headless EAGLE v6.6.0 staged `.scr` dry-run validation (`validate_edit_script(..., keep_staged=True)`), structured DRC, routing status, and copper rendering.
3. **`eagle6-freerouting`** (`../eagle6-freerouting`) — Automated OSHPark-class DRU advisor (`suggest-dru`), Specctra DSN/SES bridge, and headless FreeRouting v2.5.0 autorouting (`route`).

## Core Safety Invariants
- **Read-Only Source Boards:** Original `.brd` and `.sch` files are never modified on disk.
- **Script-First Output:** All winning layout changes are delivered as human-reviewable EAGLE `.scr` scripts (placement `.scr` + routing `.scr`) for execution in CadSoft EAGLE v6.6.0 GUI with full Undo support.
- **Isolated Staging & Routing:** Intermediate staged `.brd` copies live under `eagle6-mcp`'s `staging_root`, and each candidate's FreeRouting artifacts live in its own `runs/<experiment>/routing/<label>/` subdirectory.
- **Strict Decoupling:** Each sibling plugin runs inside its own `pyenv` virtualenv via subprocess JSON adapters.

## Quick Start

### 1. Environment Setup
Requires Linux, CadSoft EAGLE v6.6.0 (`xvfb-run`), FreeRouting v2.5.0, and the three sibling `pyenv` virtual environments (`eagle6-placer`, `eagle6-mcp`, `eagle6-freerouting`).

```bash
pyenv virtualenv 3.13.1 eagle6-workflow
pyenv activate eagle6-workflow
pip install -r requirements.txt
pip install -e .
```

### 2. Validate Configuration (`--dry-run`)
```bash
eagle6-workflow run configs/experiments.yaml --dry-run
```

### 3. Run an Experiment
```bash
# Run a single named experiment
eagle6-workflow run configs/experiments.yaml -e prpp_scattered_suggest_dru

# Run multiple experiments
eagle6-workflow run configs/experiments.yaml -e prpp_scattered_suggest_dru -e prpp_scattered_mirror_smd
```

Outputs are written to `runs/<experiment_name>/`:
- `results.json` — full structured metrics for every candidate (and optional unmodified baseline)
- `summary.md` — ranked comparison table and ready-to-run EAGLE GUI `SCRIPT` commands
- `<winner>_routed_all_copper.png` — 200 DPI copper render of the winning board

### 4. Run Unit Tests
```bash
pytest -v
```

## Documentation
- **[User Manual](doc/user-manual.md)** — installation, `experiments.yaml` authoring, interpreting reports, DRU selection, and EAGLE GUI execution.
- **[Technical Specification](doc/specification.md)** — architecture, stage contracts, subprocess adapter protocol, and lexicographical ranking rules.
- **[Closed-Loop Workflow Proposal](doc/2026-11-26_closed-loop-workflow-proposal.md)** — motivation and evaluation questions.
- **[Feature 01: Closed-Loop Harness](doc/features/01_closed_loop_harness.md)** — implementation summary and verification.
- **[Proof-of-Concept Walkthrough](doc/walkthroughs/2026-11-26_prpp-mcu-scattered-closed-loop-poc.md)** — empirical `prpp-mcu_scattered.brd` results showing Placer Rank #3 winning closed-loop routing across both `microvia-3mil` and OSHPark 6 mil DRUs.
