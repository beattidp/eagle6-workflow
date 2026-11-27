# `eagle6-workflow` User Manual (Preliminary)

*Status: Preliminary (`v0.2.0-harness`) — Last Updated: 2026-11-26*

## 1. Overview
`eagle6-workflow` automates the closed-loop CadSoft EAGLE v6.6.0 PCB design flow:
1. Generate multiple placement candidates (`eagle6-placer`).
2. Dry-run each candidate on an isolated staged copy in headless EAGLE v6.6.0 (`eagle6-mcp`).
3. Autoroute every surviving candidate with FreeRouting v2.5.0 (`eagle6-freerouting`).
4. Run post-route EAGLE DRC and routing analysis (`eagle6-mcp`) and rank candidates by actual routability rather than proxy wirelength alone.
5. Deliver a winning pair of human-reviewable `.scr` scripts you can run inside EAGLE v6.6.0 GUI with full Undo support.

Your original `.brd` and `.sch` files are **never modified**.

---

## 2. Prerequisites
Ensure the following are installed on Linux:
- **CadSoft EAGLE v6.6.0** (`/opt/eagle-6.6.0/bin/eagle`) and `xvfb-run`.
- **FreeRouting v2.5.0** (JAR or native binary configured for `eagle6-freerouting`).
- **Three sibling `pyenv` environments** (each installed editable in its own repo):
  - `eagle6-placer` (`~/.pyenv/versions/eagle6-placer/bin/eagle6-placer`)
  - `eagle6-mcp` (`~/.pyenv/versions/eagle6-mcp/bin/python`)
  - `eagle6-freerouting` (`~/.pyenv/versions/eagle6-freerouting/bin/eagle6-freerouting`)

If your binaries live in non-standard locations, override them via environment variables:
```bash
export EAGLE6_PLACER_BIN=/path/to/eagle6-placer
export EAGLE6_FREEROUTING_BIN=/path/to/eagle6-freerouting
export EAGLE6_MCP_PYTHON=/path/to/eagle6-mcp-python
```

---

## 3. Installation
```bash
cd /home/<username>/Documents/antigravity/eagle6-workflow
pyenv activate eagle6-workflow
pip install -r requirements.txt
pip install -e .
```

Verify the installation:
```bash
pytest -v
eagle6-workflow run configs/experiments.yaml --dry-run
```

---

## 4. Preparing Your Board Before Running
Before running a closed-loop placement + routing experiment on a board:
1. **Lock mechanically constrained parts (`locked="yes"`):** Lock connectors, mounting holes, switches, displays, and any fixed anchor ICs/crystals in EAGLE GUI so `eagle6-placer` treats them as immobile anchors.
2. **Choose `mode`:**
   - Use `mode: place` when unlocked components start **off-board** (fresh Schematic → Board) or are badly scattered.
   - Use `mode: polish` when components are **already on-board** and need local untangling and rotation polish.
3. **Choose `dru_mode`:**
   - `dru_mode: suggest` (recommended default): runs `eagle6-freerouting suggest-dru`, which inspects fine-pitch SMD/BGA geometry and emits an OSHPark-class EAGLE v6.6.0-compliant `.dru` (e.g. `standard-6mil`: `6 mil` / `0.1524 mm` trace & space, `10 mil` / `0.254 mm` drill, `20 mil` / `0.508 mm` via).
   - `dru_mode: file`: points to a specific manufacturer `.dru` file (for example `~/github/OSHPark/OSHPark-Eagle-Tools/dru/oshpark-2layer.dru` or `oshpark-4layer.dru`).
   - `dru_mode: embedded`: uses the `<designrules>` already embedded inside the `.brd` file.

---

## 5. Configuring `configs/experiments.yaml`
Edit [configs/experiments.yaml](../configs/experiments.yaml) (or create your own YAML file):

```yaml
defaults:
  candidates: 3
  seed: 42
  steps: 5000
  max_passes: 15
  timeout_s: 120.0
  render_winner: true
  output_root: ../runs

experiments:
  - name: my_board_place_6mil
    board_path: /path/to/my_board.brd
    mode: place
    candidates: 3
    allow_mirror: false
    dru_mode: suggest
    run_baseline: false

  - name: my_board_oshpark_2layer
    board_path: /path/to/my_board.brd
    mode: place
    candidates: 3
    allow_mirror: true
    dru_mode: file
    dru_path: ~/github/OSHPark/OSHPark-Eagle-Tools/dru/oshpark-2layer.dru
    run_baseline: false
```

---

## 6. Running Experiments

### Dry-Run (Validate YAML & Paths Only)
```bash
eagle6-workflow run configs/experiments.yaml --dry-run
```

### Run One or More Named Experiments
```bash
eagle6-workflow run configs/experiments.yaml -e prpp_scattered_suggest_dru
eagle6-workflow run configs/experiments.yaml -e prpp_scattered_suggest_dru -e prpp_scattered_mirror_smd
```

### Run All Experiments in the File
```bash
eagle6-workflow run configs/experiments.yaml
```

---

## 7. Reading the Results
Each experiment writes its artifacts to `runs/<experiment_name>/`:
- **`summary.md`**: Ranked Markdown table comparing every candidate (and optional unmodified `Base` control) on:
  - `Placer Rank` & `Placer Cost` (proxy metric)
  - `FR Viols` (FreeRouting violations)
  - `DRC Errs` & `Edge Warns` (EAGLE v6.6.0 DRC errors and `DRC_COPPER_DIMENSION` warnings)
  - `Non-Pour Airwires` (true unrouted signal nets — target is `0`)
  - `Pour Airwires` (remaining airwires on auto-detected polygon-pour nets like `GND` / `VMOT`)
  - `Vias`, `Length (mm)`, and `Route Time (s)`
  - `Placer Rank #1 Won Closed-Loop?` (`true` / `false`)
- **`results.json`**: Complete machine-readable dataset for plotting or cross-experiment aggregation.
- **`<winner>_routed_all_copper.png`**: 200 DPI copper render of the winning candidate.

---

## 8. Applying the Winner in CadSoft EAGLE v6.6.0 GUI
1. Open your original `.brd` (with its paired `.sch` open so forward/back-annotation stays active) in **CadSoft EAGLE v6.6.0**.
2. If the experiment used a suggested or external `.dru` file, load it in **Tools → DRC → Load...** first so EAGLE's active design rules match the routed traces and drills.
3. Copy the `SCRIPT` commands from the bottom of `runs/<experiment_name>/summary.md` into the EAGLE command bar:
   ```eagle
   SCRIPT '/abs/path/to/runs/<exp>/placement/candidates/<winner>.scr';
   SCRIPT '/abs/path/to/runs/<exp>/routing/<winner>/<winner>_routed.scr';
   RATSNEST;
   ```
4. Run **Tools → DRC → Check** in EAGLE GUI to confirm final clearances and inspect any remaining pour-net connections (polygon pours fill automatically on `RATSNEST;`).
5. Because both steps execute as native EAGLE scripts, you can press **Undo** at any time to revert cleanly.

---

## 9. Troubleshooting
- **FreeRouting times out (`Stage 3 FreeRouting error`):**
  - Check whether the DRU trace width + clearance is too wide for fine-pitch ICs (for example, `10 mil` trace + `10 mil` wire-wire clearance cannot easily fan out `0.635 mm` SSOP-16 or `0.65 mm` TSSOP20 pins on 2 layers; switch to `dru_mode: suggest` or `oshpark-2layer.dru` at `6 mil` / `10 mil` drill, or increase `timeout_s`).
- **A candidate shows `FAIL (placement gate)`:**
  - Stage 2 detected either a headless EAGLE script error or a new placement DRC error (`drc_delta > 0`) and disqualified that candidate before spending FreeRouting time on it. Check `results.json` for `error_message`.
- **Remaining airwires only on `GND` or power nets:**
  - FreeRouting routes point-to-point traces while EAGLE copper pours (`<polygon>`) connect pour pads when `RATSNEST;` runs in EAGLE GUI. Add stitching vias or check polygon `isolate` / `rank` settings if any pour islands remain after `RATSNEST;`.
