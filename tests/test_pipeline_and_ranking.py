"""Unit tests for ExperimentSpec, CandidateRanker, ClosedLoopPipeline, ReportWriter, and CLI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from eagle6_workflow.cli import load_experiments_yaml, main
from eagle6_workflow.models import CandidateOutcome, ExperimentSpec, PlacementCandidate
from eagle6_workflow.pipeline import ClosedLoopPipeline
from eagle6_workflow.ranking import CandidateRanker


def test_experiment_spec_validation(tmp_path: Path) -> None:
    brd = tmp_path / "board.brd"
    brd.write_text("<eagle/>", encoding="utf-8")

    with pytest.raises(ValueError, match="Unsupported mode"):
        ExperimentSpec(name="bad", board_path=brd, mode="unknown")

    with pytest.raises(ValueError, match="dru_path is required"):
        ExperimentSpec(name="bad_dru", board_path=brd, dru_mode="file", dru_path=None)

    with pytest.raises(ValueError, match="candidates must be >= 1"):
        ExperimentSpec(name="bad_k", board_path=brd, candidates=0)


def test_candidate_ranker_lexicographical_hierarchy() -> None:
    """Verify hard gates and quality tie-breakers match the empirical PoC hierarchy."""
    # Reproduces the exact prpp-mcu_scattered.brd outcome where Placer #3 beats #1 and #2.
    cand1 = CandidateOutcome(
        label="cand01_seed42",
        placer_rank=1,
        placer_total_cost=558.28,
        placement_gate_passed=True,
        route_succeeded=True,
        drc_error_count=0,
        freerouting_violations=1,
        non_pour_unrouted_count=2,
        drc_edge_warning_count=4,
        pour_airwire_count=11,
        total_vias=44,
        total_routed_length_mm=683.16,
    )
    cand2 = CandidateOutcome(
        label="cand02_seed43",
        placer_rank=2,
        placer_total_cost=559.34,
        placement_gate_passed=True,
        route_succeeded=True,
        drc_error_count=0,
        freerouting_violations=0,
        non_pour_unrouted_count=0,
        drc_edge_warning_count=0,
        pour_airwire_count=10,
        total_vias=64,
        total_routed_length_mm=691.49,
    )
    cand3 = CandidateOutcome(
        label="cand03_seed44",
        placer_rank=3,
        placer_total_cost=586.00,
        placement_gate_passed=True,
        route_succeeded=True,
        drc_error_count=0,
        freerouting_violations=0,
        non_pour_unrouted_count=0,
        drc_edge_warning_count=0,
        pour_airwire_count=10,
        total_vias=45,
        total_routed_length_mm=691.02,
    )
    failed_gate = CandidateOutcome(
        label="cand04_failed",
        placer_rank=4,
        placer_total_cost=100.0,
        placement_gate_passed=False,
        route_succeeded=False,
    )

    ranked = CandidateRanker.rank([cand1, cand2, failed_gate, cand3])
    assert [c.label for c in ranked] == [
        "cand03_seed44",
        "cand02_seed43",
        "cand01_seed42",
        "cand04_failed",
    ]
    assert [c.closed_loop_rank for c in ranked] == [1, 2, 3, 4]
    winner = CandidateRanker.select_winner(ranked)
    assert winner is not None
    assert winner.label == "cand03_seed44"


class _FakePlacer:
    def generate_candidates(
        self, spec: ExperimentSpec, output_dir: Path
    ) -> list[PlacementCandidate]:
        cand_dir = output_dir / "candidates"
        cand_dir.mkdir(parents=True, exist_ok=True)
        out: list[PlacementCandidate] = []
        for rank, seed, cost in [(1, 42, 558.0), (2, 43, 560.0), (3, 44, 585.0)]:
            scr = cand_dir / f"cand{rank:02d}_seed{seed}.scr"
            scr.write_text(f"# seed {seed}\nRATSNEST;\n", encoding="utf-8")
            out.append(
                PlacementCandidate(
                    rank=rank,
                    seed=seed,
                    mode=spec.mode,
                    passed_audit=True,
                    violation_count=0,
                    total_cost=cost,
                    weighted_mst_wirelength_mm=380.0,
                    raw_mst_wirelength_mm=620.0,
                    airwire_crossings=28,
                    congestion_penalty=55.0,
                    runtime_seconds=1.0,
                    script_path=scr,
                )
            )
        return out


class _FakeEagleMcp:
    def __init__(self, work_dir: Path) -> None:
        self.work_dir = work_dir
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.counter = 0

    def get_pour_nets(self, brd_path: Path) -> list[str]:
        return ["GND", "VMOT"]

    def validate_script(
        self,
        brd_path: Path,
        script_content: str,
        *,
        run_checks: bool = True,
        keep_staged: bool = True,
    ) -> dict[str, Any]:
        self.counter += 1
        # Simulate Candidate 2 failing placement DRC gate
        if "seed 43" in script_content:
            return {
                "success": True,
                "staged_brd_path": str(self.work_dir / f"staged_{self.counter}.brd"),
                "drc_delta": {"errors_before": 0, "errors_after": 2},
            }
        staged = self.work_dir / f"staged_{self.counter}.brd"
        staged.write_text(script_content, encoding="utf-8")
        return {
            "success": True,
            "staged_brd_path": str(staged),
            "drc_delta": {"errors_before": 0, "errors_after": 0},
        }

    def run_drc(self, brd_path: Path, dru_path: Path | None = None) -> dict[str, Any]:
        text = brd_path.read_text(encoding="utf-8")
        if "cand01_seed42" in text:
            return {
                "error_count": 0,
                "warnings": [{"code": "DRC_COPPER_DIMENSION", "signal": "NRST-"}],
            }
        return {"error_count": 0, "warnings": []}

    def get_routing_status(self, brd_path: Path) -> list[dict[str, Any]]:
        text = brd_path.read_text(encoding="utf-8")
        if "cand01_seed42" in text:
            return [
                {"signal": "GND", "routed_length_mm": 100.0, "via_count": 5, "airwire_count": 4},
                {"signal": "USBDP", "routed_length_mm": 20.0, "via_count": 1, "airwire_count": 1},
            ]
        return [
            {"signal": "GND", "routed_length_mm": 110.0, "via_count": 4, "airwire_count": 3},
            {"signal": "USBDP", "routed_length_mm": 22.0, "via_count": 1, "airwire_count": 0},
        ]

    def render_board(
        self, brd_path: Path, *, preset: str = "all_copper", dpi: int = 200
    ) -> Path:
        png = self.work_dir / "winner.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\nfake")
        return png


class _FakeFreerouting:
    def __init__(self) -> None:
        self.routed_dirs: list[Path] = []

    def suggest_dru(self, brd_path: Path, output_path: Path) -> dict[str, Any]:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("description[en] = <b>mock</b>\nmsWidth = 0.1524mm\n", encoding="utf-8")
        return {"tier": "standard-6mil", "dru_path": str(output_path)}

    def route_board(
        self,
        brd_path: Path,
        output_scr: Path,
        *,
        dru_path: Path | None = None,
        profile: str | None = None,
        max_passes: int = 15,
        timeout_s: float = 120.0,
    ) -> dict[str, Any]:
        output_scr.parent.mkdir(parents=True, exist_ok=True)
        output_scr.write_text(f"# routed {output_scr.name}\nRATSNEST;\n", encoding="utf-8")
        self.routed_dirs.append(output_scr.parent)
        is_cand1 = "cand01_seed42" in output_scr.name
        return {
            "scr_path": str(output_scr),
            "violation_count": 1 if is_cand1 else 0,
            "unrouted_count": 1 if is_cand1 else 0,
            "elapsed_s": 12.5,
        }


def test_closed_loop_pipeline_end_to_end_with_mocks(tmp_path: Path) -> None:
    """Exercise Stages 0–5, placement DRC gate disqualification, ranking, and reports."""
    brd = tmp_path / "demo.brd"
    brd.write_text("<eagle/>", encoding="utf-8")

    spec = ExperimentSpec(
        name="mock_exp",
        board_path=brd,
        mode="place",
        candidates=3,
        dru_mode="suggest",
        run_baseline=True,
        render_winner=True,
        output_root=tmp_path / "runs",
    )

    fake_fr = _FakeFreerouting()
    pipeline = ClosedLoopPipeline(
        placer=_FakePlacer(),
        eagle_mcp=_FakeEagleMcp(tmp_path / "staging"),
        freerouting=fake_fr,
    )

    result = pipeline.run(spec)

    # Candidate 2 failed placement gate -> must NOT be routed; baseline + cand1 + cand3 routed
    assert len(fake_fr.routed_dirs) == 3
    assert len(set(fake_fr.routed_dirs)) == 3  # isolated directory per candidate

    assert result.baseline is not None
    assert result.baseline.route_succeeded is True
    assert result.winner is not None
    assert result.winner.label == "cand03_seed44"
    assert result.placer_rank1_won is False
    assert result.winner.render_path is not None
    assert result.winner.render_path.is_file()

    # Verify results.json and summary.md written cleanly
    json_path = result.output_dir / "results.json"
    md_path = result.output_dir / "summary.md"
    assert json_path.is_file()
    assert md_path.is_file()

    saved = json.loads(json_path.read_text(encoding="utf-8"))
    assert saved["winner"]["label"] == "cand03_seed44"
    assert saved["placer_rank1_won"] is False

    md_text = md_path.read_text(encoding="utf-8")
    assert "cand03_seed44" in md_text
    assert "FAIL (placement gate)" in md_text
    assert "SCRIPT '" in md_text


def test_cli_load_yaml_and_dry_run() -> None:
    cfg = Path(__file__).resolve().parent.parent / "configs" / "experiments.yaml"
    specs = load_experiments_yaml(cfg)
    assert len(specs) >= 3
    assert specs[0].name == "prpp_scattered_suggest_dru"
    assert main(["run", str(cfg), "--dry-run"]) == 0
