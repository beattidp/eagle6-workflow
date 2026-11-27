"""End-to-end closed-loop PCB workflow orchestrator (Stages 0 through 5).

Safety invariants enforced by this orchestrator:
- Source ``.brd`` and ``.sch`` files are strictly read-only.
- Every placement and routing script is applied only to isolated staged copies
  materialized by ``eagle6-mcp`` (``keep_staged=True``).
- Every candidate's FreeRouting artifacts live in a dedicated subdirectory
  (``routing/candXX/``) so ``.dsn``/``.ses``/``_report.json`` files never collide.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from eagle6_workflow.adapters import (
    AdapterError,
    EagleMcpPort,
    FreeroutingPort,
    PlacerPort,
    SubprocessEagleMcpAdapter,
    SubprocessFreeroutingAdapter,
    SubprocessPlacerAdapter,
)
from eagle6_workflow.models import (
    CandidateOutcome,
    ExperimentResult,
    ExperimentSpec,
    PlacementCandidate,
    ToolchainConfig,
)
from eagle6_workflow.ranking import CandidateRanker
from eagle6_workflow.reporting import ReportWriter


class ClosedLoopPipeline:
    """Orchestrates Stages 0–5 for a single :class:`ExperimentSpec`."""

    def __init__(
        self,
        *,
        placer: PlacerPort | None = None,
        eagle_mcp: EagleMcpPort | None = None,
        freerouting: FreeroutingPort | None = None,
        toolchain: ToolchainConfig | None = None,
    ) -> None:
        cfg = toolchain or ToolchainConfig()
        self.placer: PlacerPort = placer or SubprocessPlacerAdapter(cfg)
        self.eagle_mcp: EagleMcpPort = eagle_mcp or SubprocessEagleMcpAdapter(cfg)
        self.freerouting: FreeroutingPort = freerouting or SubprocessFreeroutingAdapter(cfg)

    def run(self, spec: ExperimentSpec) -> ExperimentResult:
        """Execute all stages for ``spec``, write reports, and return :class:`ExperimentResult`."""
        t0 = time.monotonic()
        if not spec.board_path.is_file():
            raise FileNotFoundError(f"Source board not found: {spec.board_path}")

        run_dir = (spec.output_root / spec.name).resolve()
        run_dir.mkdir(parents=True, exist_ok=True)

        # Stage 0: Identify copper pour nets and resolve target DRU.
        pour_nets = self.eagle_mcp.get_pour_nets(spec.board_path)
        pour_net_set = set(pour_nets)
        dru_used = self._resolve_dru(spec, run_dir)

        baseline: CandidateOutcome | None = None
        if spec.run_baseline:
            baseline = self._evaluate_baseline(spec, run_dir, dru_used, pour_net_set)

        # Stage 1: Multi-seed placement candidate generation.
        placement_dir = run_dir / "placement"
        candidates = self.placer.generate_candidates(spec, placement_dir)

        # Stages 2, 3, 4: Per-candidate staged apply -> FreeRouting -> post-route DRC.
        outcomes: list[CandidateOutcome] = []
        for cand in candidates:
            outcome = self._evaluate_candidate(spec, cand, run_dir, dru_used, pour_net_set)
            outcomes.append(outcome)

        # Stage 5: Lexicographical ranking, optional winner render, and report export.
        ranked = CandidateRanker.rank(outcomes)
        winner = CandidateRanker.select_winner(ranked)

        if spec.render_winner and winner is not None and winner.staged_routed_brd is not None:
            rendered = self.eagle_mcp.render_board(
                winner.staged_routed_brd, preset="all_copper", dpi=200
            )
            dst_png = run_dir / f"{winner.label}_routed_all_copper.png"
            if rendered.is_file():
                shutil.copy2(rendered, dst_png)
                winner.render_path = dst_png

        placer_rank1_won = (winner.placer_rank == 1) if winner is not None else None
        result = ExperimentResult(
            spec=spec,
            output_dir=run_dir,
            dru_used=dru_used,
            pour_nets=pour_nets,
            baseline=baseline,
            candidates=outcomes,
            ranked_candidates=ranked,
            winner=winner,
            total_elapsed_s=time.monotonic() - t0,
            placer_rank1_won=placer_rank1_won,
        )

        ReportWriter.write_all(result)
        return result

    def _resolve_dru(self, spec: ExperimentSpec, run_dir: Path) -> Path | None:
        """Resolve the ``.dru`` file according to ``spec.dru_mode``."""
        if spec.dru_mode == "embedded":
            return None
        if spec.dru_mode == "file":
            assert spec.dru_path is not None
            if not spec.dru_path.is_file():
                raise FileNotFoundError(f"Configured DRU file not found: {spec.dru_path}")
            return spec.dru_path.resolve()
        # dru_mode == "suggest"
        out_dru = run_dir / f"{spec.board_path.stem}_suggested.dru"
        self.freerouting.suggest_dru(spec.board_path, out_dru)
        return out_dru

    def _evaluate_baseline(
        self,
        spec: ExperimentSpec,
        run_dir: Path,
        dru_used: Path | None,
        pour_net_set: set[str],
    ) -> CandidateOutcome:
        """Route and DRC-evaluate the unmodified original board as a control baseline."""
        outcome = CandidateOutcome(
            label="baseline",
            is_baseline=True,
            placement_gate_passed=True,
            staged_placed_brd=spec.board_path,
        )
        route_scr = run_dir / "routing" / "baseline" / f"{spec.board_path.stem}_baseline_routed.scr"
        self._route_and_verify(spec, outcome, spec.board_path, route_scr, dru_used, pour_net_set)
        return outcome

    def _evaluate_candidate(
        self,
        spec: ExperimentSpec,
        cand: PlacementCandidate,
        run_dir: Path,
        dru_used: Path | None,
        pour_net_set: set[str],
    ) -> CandidateOutcome:
        """Run Stages 2, 3, and 4 for one placement candidate."""
        label = f"cand{cand.rank:02d}_seed{cand.seed}"
        outcome = CandidateOutcome(
            label=label,
            placer_rank=cand.rank,
            seed=cand.seed,
            placer_total_cost=cand.total_cost,
            raw_mst_wirelength_mm=cand.raw_mst_wirelength_mm,
            airwire_crossings=cand.airwire_crossings,
            congestion_penalty=cand.congestion_penalty,
            placement_scr_path=cand.script_path,
        )

        # Stage 2: Staged placement apply & DRC gate.
        try:
            scr_text = cand.script_path.read_text(encoding="utf-8")
            val_res = self.eagle_mcp.validate_script(
                spec.board_path, scr_text, run_checks=True, keep_staged=True
            )
        except Exception as exc:
            outcome.error_message = f"Stage 2 placement validation error: {exc}"
            return outcome

        drc_delta = val_res.get("drc_delta") or {}
        err_delta = int(drc_delta.get("errors_after", 0)) - int(drc_delta.get("errors_before", 0))
        outcome.placement_drc_errors_delta = err_delta
        staged_brd_str = val_res.get("staged_brd_path")

        if not val_res.get("success") or not staged_brd_str or err_delta > 0:
            outcome.placement_gate_passed = False
            outcome.error_message = (
                f"Placement DRC gate failed (success={val_res.get('success')}, "
                f"drc_errors_delta={err_delta})"
            )
            return outcome

        outcome.placement_gate_passed = True
        outcome.staged_placed_brd = Path(staged_brd_str)

        # Stage 3 & Stage 4: Route isolated staged board and evaluate post-route DRC.
        route_scr = run_dir / "routing" / label / f"{label}_routed.scr"
        self._route_and_verify(
            spec, outcome, outcome.staged_placed_brd, route_scr, dru_used, pour_net_set
        )
        return outcome

    def _route_and_verify(
        self,
        spec: ExperimentSpec,
        outcome: CandidateOutcome,
        input_brd: Path,
        route_scr: Path,
        dru_used: Path | None,
        pour_net_set: set[str],
    ) -> None:
        """Execute Stage 3 (FreeRouting) and Stage 4 (post-route EAGLE apply + DRC)."""
        try:
            rt = self.freerouting.route_board(
                input_brd,
                route_scr,
                dru_path=dru_used,
                profile=spec.profile,
                max_passes=spec.max_passes,
                timeout_s=spec.timeout_s,
            )
        except (AdapterError, Exception) as exc:
            outcome.route_succeeded = False
            outcome.error_message = f"Stage 3 FreeRouting error: {exc}"
            return

        outcome.route_succeeded = True
        outcome.freerouting_violations = int(rt.get("violation_count", 0))
        outcome.freerouting_unrouted = int(rt.get("unrouted_count", 0))
        outcome.route_elapsed_s = float(rt.get("elapsed_s", 0.0))
        outcome.routed_scr_path = Path(rt.get("scr_path", route_scr))

        # Stage 4: Apply routed .scr via EAGLE SCRIPT command on a fresh staged copy.
        try:
            apply_res = self.eagle_mcp.validate_script(
                input_brd,
                f"SCRIPT '{outcome.routed_scr_path}';\n",
                run_checks=False,
                keep_staged=True,
            )
            staged_routed_str = apply_res.get("staged_brd_path")
            if not apply_res.get("success") or not staged_routed_str:
                outcome.route_succeeded = False
                outcome.error_message = (
                    f"Stage 4 routed script apply failed: {apply_res.get('stderr', '')}"
                )
                return

            outcome.staged_routed_brd = Path(staged_routed_str)
            drc = self.eagle_mcp.run_drc(outcome.staged_routed_brd, dru_path=dru_used)
            outcome.drc_error_count = int(drc.get("error_count", 0))
            outcome.drc_edge_warning_count = sum(
                1
                for w in drc.get("warnings", [])
                if w.get("code") == "DRC_COPPER_DIMENSION"
            )

            signals = self.eagle_mcp.get_routing_status(outcome.staged_routed_brd)
            self._populate_routing_metrics(outcome, signals, pour_net_set)
        except Exception as exc:
            outcome.route_succeeded = False
            outcome.error_message = f"Stage 4 post-route DRC/status error: {exc}"

    @staticmethod
    def _populate_routing_metrics(
        outcome: CandidateOutcome,
        signals: list[dict[str, object]],
        pour_net_set: set[str],
    ) -> None:
        """Split remaining airwires into non-pour vs copper-pour nets and sum vias/length."""
        total_len = 0.0
        total_vias = 0
        non_pour_airwires = 0
        non_pour_names: list[str] = []
        pour_airwires = 0
        pour_breakdown: dict[str, int] = {}

        for sig in signals:
            name = str(sig.get("signal", ""))
            total_len += float(sig.get("routed_length_mm", 0.0))  # type: ignore[arg-type]
            total_vias += int(sig.get("via_count", 0))  # type: ignore[arg-type]
            air = int(sig.get("airwire_count", 0))  # type: ignore[arg-type]
            if air > 0:
                if name in pour_net_set:
                    pour_airwires += air
                    pour_breakdown[name] = air
                else:
                    non_pour_airwires += air
                    non_pour_names.append(name)

        outcome.total_routed_length_mm = round(total_len, 3)
        outcome.total_vias = total_vias
        outcome.non_pour_unrouted_count = non_pour_airwires
        outcome.non_pour_unrouted_signals = sorted(non_pour_names)
        outcome.pour_airwire_count = pour_airwires
        outcome.pour_airwire_breakdown = pour_breakdown
