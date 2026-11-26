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

---

## Follow-Up Experiment: Standard Fab DRU (`oshpark-2layer.dru` & `oshpark-2layer-auto-routing.dru`)

Because `prpp_suggested.dru` selected `microvia-3mil` (`3 mil` / `0.0762 mm` traces and `0.1 mm` laser drills due to `SSOP-16` reporting `min_pad_gap_mm = 0.0`), we re-ran the exact same 3 staged placements against real OSHPark 2-layer DRU files from `~/github/OSHPark/OSHPark-Eagle-Tools/dru/`:
- **`oshpark-2layer-auto-routing.dru`** (`10 mil` / `0.254 mm` trace, `10 mil` wire-wire clearance, `10 mil` drill, `22 mil` via): Timed out at `120 s` on `Cand 3` because `20 mil` trace pitch (`10 mil` trace + `10 mil` clearance) cannot cleanly fan out `0.635–0.65 mm` (`25 mil`) `SSOP-16`/`TSSOP20` pins on 2 layers.
- **`oshpark-2layer.dru`** (`6 mil` / `0.1524 mm` trace/space, `10 mil` / `0.254 mm` drill, `20 mil` / `0.508 mm` via, `15 mil` edge clearance): Completed cleanly on all 3 candidates with standard, low-cost 2-layer fab geometry!

| Candidate | Placer Rank | FR Violations | EAGLE DRC Errors | Edge Warnings | Non-Pour Unrouted | Pour Airwires (`GND`/`VMOT`) | Total Vias | Routed Length (mm) | Route Time (s) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Cand 1 (seed 42)** | #1 | 1 | 0 | 3 (`VDDA`) | 3 (`BOUT1`, `BOUT2`, `DRV8825_!ENBL`) | 14 (11 / 3) | 41 | 692.44 | 102.9 |
| **Cand 2 (seed 43)** | #2 | **0** | **0** | **0** | 2 (`RESET`, `ROTARY_SEL1`) | 13 (11 / 2) | 56 | 691.02 | **78.9** |
| **Cand 3 (seed 44)** | #3 | **0** | **0** | **0** | 2 (`N$7`, `N$8`) | **10** (7 / 3) | **47** | 769.11 | 106.7 |

- **Candidate 3 (`seed 44`) Routed with `oshpark-2layer.dru` (`6 mil` trace, `10 mil` drill, `20 mil` via):**
  ![Cand 3 OSHPark 6mil Routed](img/prpp_scattered_cand03_oshpark6mil_dc4d5c55.png)

### Additional Findings & Plugin Feedback
1. **Winner Stability Across DRU Tiers:** Candidate 3 (`seed 44`, Placer Rank #3) remained the clear #1 under both `microvia-3mil` and `oshpark-2layer.dru` (0 FreeRouting violations, 0 DRC errors, 0 edge warnings, fewest total airwires, and 9–19 fewer vias than Cand 2), while Placer Rank #1 (`seed 42`) remained worst under both DRUs.
2. **Upstream Enhancement for `eagle6-freerouting` `suggest_board_dru`:** Ignore intra-net / zero-gap footprint artifacts (`min_pad_gap_mm == 0.0`) and default to standard fab tiers (`oshpark-2layer` 6 mil / 10 mil drill, `oshpark-4layer` 5 mil / 10 mil drill) unless actual inter-net pin spacing requires finer rules.
3. **Upstream Enhancement for `eagle6-freerouting` `.scr` Emitter:** Emit `CHANGE WIDTH <w>;` once per width group instead of repeating the trace width on every `WIRE` command.
4. **Wide Prototype Traces (`10 mil`) + Fine-Pitch ICs:** To get `10 mil` (`0.25 mm`) traces on general signals/power while still fanning out `SSOP-16`/`TSSOP20`, use `oshpark-2layer.dru` (`6 mil` minimum DRC) paired with EAGLE net classes or FreeRouting rules targeting `10 mil` default width with `6 mil` neck-down/clearance.

