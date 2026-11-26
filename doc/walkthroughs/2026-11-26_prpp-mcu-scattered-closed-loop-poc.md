# Closed-Loop Proof-of-Concept: `prpp-mcu_scattered.brd` (Initial Placement → Autoroute → DRC)

*Date: 2026-11-26*

## Objective
Validate the full 3-plugin closed-loop workflow (`eagle6-placer` → `eagle6-mcp` → `eagle6-freerouting`) on a fresh-from-schematic board (`prpp-mcu_scattered.brd`, `50 × 35 mm`, 2-layer, 41 components: 8 locked anchors on-board, 33 unlocked components starting off-board at `x < 0`).

## Stage-by-Stage Execution

### Stage 0 — Pre-Placement Audit & DRU Analysis
- **Board:** `../eagle6-placer/tests/fixtures/user-provided/prpp-mcu_scattered.brd` (read-only; never mutated)
- **Locked Anchors (8):** `C1`, `IC1`, `J1`, `J2`, `J3`, `J4`, `J5`, `X1`
- **Unlocked Off-Board Parts (33):** `C2–C13`, `R1–R15`, `SJ1–SJ3`, `U1–U3`
- **Initial Metrics:** Raw MST wirelength `1984.71 mm`, `299` airwire crossings, `33` outside-board violations, `97` unrouted airwires across `44` signals (`2` copper polygons: `GND`, `VMOT`).
- **DRU Advisor (`suggest_board_dru`):** Embedded EAGLE default DRU (`8 mil` clearance / `10 mil` trace / `24 mil` drill) struggled on fine-pitch `SSOP-16` / `TSSOP20` (`279.1 s`, `23` unrouted, `29` violations). Switching to the generated EAGLE v6.6.0-compliant `prpp_suggested.dru` (`microvia-3mil`, `0.0762 mm` trace/clearance, `0.1 mm` drill / `0.25 mm` via) cut routing time by **5.5×** (`43–51 s`) and eliminated routing violations.

### Stage 1 — Multi-Seed Coarse-to-Fine Placement (`place_board`)
- Ran `eagle6-placer`'s `place_board(candidates=3, keep_all_candidates=True, preview=True)` with default keep-side (`allow_mirror=False`).
- All 3 candidates placed all 33 unlocked parts inside the board with **0 placement audit violations** (raw MST reduced by **68%**, from `1984.71 mm` to `619–633 mm`; crossings reduced by **90%**, from `299` to `28–30`).

![Before/After Placement Preview](img/prpp_scattered_place_preview_e9c2c281.png)

### Stage 2 — Staged Application & Placement DRC Gate (`validate_edit_script(..., keep_staged=True)`)
- Every candidate applied cleanly on an isolated staged copy under `/tmp/eagle6-mcp-staging/` (`exit_code=0`, 33 parts moved, 0 locked parts touched, **0 new DRC errors**).

### Stages 3 & 4 — Autorouting (`route_board`) + Post-Route EAGLE DRC (`run_drc`)

| Candidate | Placer Rank | Placer Cost | Raw MST (mm) | Crossings | Congestion | FR Violations | EAGLE DRC Errors | Edge Warnings | Non-Pour Unrouted | Pour Airwires (`GND`/`VMOT`) | Total Vias | Routed Length (mm) | Route Time (s) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Cand 1 (seed 42)** | #1 | **558.28** | 632.87 | 28 | 58.0 | 1 | 0 | 4 (`NRST-`) | 2 (`USBDP`, `VDDA`) | 11 (8 / 3) | 44 | 683.16 | 50.6 |
| **Cand 2 (seed 43)** | #2 | 559.34 | **619.26** | 30 | **53.0** | **0** | **0** | **0** | **0** (42/42) | **9** (7 / 2) | 64 | 691.49 | **42.8** |
| **Cand 3 (seed 44)** | #3 | 586.00 | 632.26 | 28 | 94.0 | **0** | **0** | **0** | **0** (42/42) | 10 (7 / 3) | **45** | 691.02 | 47.9 |

#### Routed Renders (All Copper, 200 DPI)
- **Candidate 2 (seed 43 — 0 DRC errors, 0 edge warnings, 9 pour airwires, 64 vias):**
  ![Cand 2 Routed](img/prpp_scattered_cand02_routed_46be49c3.png)
- **Candidate 3 (seed 44 — 0 DRC errors, 0 edge warnings, 10 pour airwires, 45 vias — Winner on Via Count):**
  ![Cand 3 Routed](img/prpp_scattered_cand03_routed_cfc4b4c4.png)

## Key Empirical Findings
1. **Closed-Loop Ranking Beat Placer Proxy #1:** Candidate #1 (lowest placer proxy cost `558.28`) left 2 non-pour signal airwires (`USBDP`, `VDDA`), 1 FreeRouting violation, and 4 board-edge clearance warnings (`NRST-` at `0.307 mm` vs `0.500 mm`). Both Candidate #2 and Candidate #3 routed **100% of all 42 non-pour signal nets** with **0 FreeRouting violations, 0 DRC errors, and 0 edge warnings**.
2. **Via-Count Winner Was Placer Rank #3:** Candidate #3 (`seed 44`) achieved the same 0-error, 42/42 signal completion as Candidate #2 while using **19 fewer vias** (`45` vs `64`) and nearly identical total trace length (`691.02 mm` vs `691.49 mm`).
3. **Orchestration Insights for `src/` Benchmark Harness:**
   - Isolate each candidate's routing output into its own subdirectory (`routing/candXX/`) so `.dsn`/`.ses`/`_report.json` files never collide.
   - Invoke `route_board` sequentially over stdio MCP (or via parallel Python worker subprocesses) to avoid hitting MCP tool timeouts.
   - Chaining `SCRIPT '<routed.scr>';` via `validate_edit_script(..., keep_staged=True)` cleanly materializes placed+routed staged boards in ~2 seconds per candidate.

## EAGLE GUI Execution (Winner: Candidate 3, `seed 44`)
To apply the winning placement + routing in CadSoft EAGLE v6.6.0 GUI with full Undo support (after loading `prpp_suggested.dru` in EAGLE DRC):
```eagle
SCRIPT '<repo>/runs/poc_prpp_scattered/placement/candidates/prpp-mcu_scattered_cand03_seed44.scr';
SCRIPT '<repo>/runs/poc_prpp_scattered/routing_dru/cand03/cand03_seed44_routed.scr';
RATSNEST;
```
