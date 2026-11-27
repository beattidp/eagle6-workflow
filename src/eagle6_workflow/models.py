"""Domain models and configuration dataclasses for ``eagle6-workflow``.

All filesystem paths avoid hardcoded user home directories by defaulting to
:meth:`pathlib.Path.home` or environment variable overrides.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ToolchainConfig:
    """Locations of the three decoupled sibling plugin executables.

    Each sibling plugin runs inside its own ``pyenv`` virtual environment so
    dependencies stay strictly isolated across repositories.
    """

    placer_bin: Path = field(
        default_factory=lambda: Path(
            os.environ.get(
                "EAGLE6_PLACER_BIN",
                str(Path.home() / ".pyenv" / "versions" / "eagle6-placer" / "bin" / "eagle6-placer"),
            )
        ).expanduser()
    )
    freerouting_bin: Path = field(
        default_factory=lambda: Path(
            os.environ.get(
                "EAGLE6_FREEROUTING_BIN",
                str(
                    Path.home()
                    / ".pyenv"
                    / "versions"
                    / "eagle6-freerouting"
                    / "bin"
                    / "eagle6-freerouting"
                ),
            )
        ).expanduser()
    )
    eagle_mcp_python: Path = field(
        default_factory=lambda: Path(
            os.environ.get(
                "EAGLE6_MCP_PYTHON",
                str(Path.home() / ".pyenv" / "versions" / "eagle6-mcp" / "bin" / "python"),
            )
        ).expanduser()
    )


@dataclass
class ExperimentSpec:
    """Declarative specification for a single closed-loop benchmark experiment."""

    name: str
    board_path: Path
    mode: str = "place"  # "place" | "polish"
    candidates: int = 3
    seed: int = 42
    steps: int = 5000
    allow_mirror: bool = False
    allow_mirror_specs: list[str] | None = None
    restrict_mirror_specs: list[str] | None = None
    proximity_groups: list[list[str]] | None = None
    dru_mode: str = "suggest"  # "suggest" | "file" | "embedded"
    dru_path: Path | None = None
    profile: str | None = None
    max_passes: int = 15
    timeout_s: float = 120.0
    run_baseline: bool = False
    render_winner: bool = True
    output_root: Path = field(default_factory=lambda: Path("runs"))
    # Optional placer cost weights (None keeps eagle6-placer defaults)
    displacement_weight: float | None = None
    crossing_weight: float | None = None
    congestion_weight: float | None = None
    pour_net_weight: float | None = None

    def __post_init__(self) -> None:
        self.board_path = Path(self.board_path).expanduser()
        self.output_root = Path(self.output_root).expanduser()
        if self.dru_path is not None:
            self.dru_path = Path(self.dru_path).expanduser()
        if self.mode not in {"place", "polish"}:
            raise ValueError(f"Unsupported mode {self.mode!r}; expected 'place' or 'polish'.")
        if self.dru_mode not in {"suggest", "file", "embedded"}:
            raise ValueError(
                f"Unsupported dru_mode {self.dru_mode!r}; expected 'suggest', 'file', or 'embedded'."
            )
        if self.dru_mode == "file" and self.dru_path is None:
            raise ValueError("dru_path is required when dru_mode='file'.")
        if self.candidates < 1:
            raise ValueError("candidates must be >= 1.")

    @classmethod
    def from_dict(cls, data: dict[str, Any], base_dir: Path | None = None) -> ExperimentSpec:
        """Build an :class:`ExperimentSpec` from a parsed YAML/JSON mapping."""
        raw = dict(data)
        board = Path(raw["board_path"]).expanduser()
        if not board.is_absolute() and base_dir is not None:
            board = (base_dir / board).resolve()
        raw["board_path"] = board

        if raw.get("dru_path"):
            dru = Path(raw["dru_path"]).expanduser()
            if not dru.is_absolute() and base_dir is not None:
                dru = (base_dir / dru).resolve()
            raw["dru_path"] = dru

        if raw.get("output_root"):
            out = Path(raw["output_root"]).expanduser()
            if not out.is_absolute() and base_dir is not None:
                out = (base_dir / out).resolve()
            raw["output_root"] = out

        return cls(**raw)

    def to_dict(self) -> dict[str, Any]:
        """Serialize specification to a JSON-compatible dictionary."""
        d = asdict(self)
        d["board_path"] = str(self.board_path)
        d["output_root"] = str(self.output_root)
        d["dru_path"] = str(self.dru_path) if self.dru_path is not None else None
        return d


@dataclass(frozen=True)
class PlacementCandidate:
    """Single placement candidate entry parsed from ``candidates_manifest.json``."""

    rank: int
    seed: int
    mode: str
    passed_audit: bool
    violation_count: int
    total_cost: float
    weighted_mst_wirelength_mm: float
    raw_mst_wirelength_mm: float
    airwire_crossings: int
    congestion_penalty: float
    runtime_seconds: float
    script_path: Path
    report_path: Path | None = None

    @classmethod
    def from_manifest_entry(cls, entry: dict[str, Any]) -> PlacementCandidate:
        """Construct from one item in ``eagle6-placer``'s ``candidates_manifest.json``."""
        return cls(
            rank=int(entry["rank"]),
            seed=int(entry["seed"]),
            mode=str(entry.get("mode", "place")),
            passed_audit=bool(entry["passed_audit"]),
            violation_count=int(entry["violation_count"]),
            total_cost=float(entry["total_cost"]),
            weighted_mst_wirelength_mm=float(entry["weighted_mst_wirelength_mm"]),
            raw_mst_wirelength_mm=float(entry["raw_mst_wirelength_mm"]),
            airwire_crossings=int(entry["airwire_crossings"]),
            congestion_penalty=float(entry["congestion_penalty"]),
            runtime_seconds=float(entry.get("runtime_seconds", 0.0)),
            script_path=Path(entry["script_path"]),
            report_path=Path(entry["report_path"]) if entry.get("report_path") else None,
        )


@dataclass
class CandidateOutcome:
    """Complete closed-loop evaluation outcome for a candidate (or unmodified baseline)."""

    label: str
    is_baseline: bool = False
    placer_rank: int | None = None
    seed: int | None = None
    placer_total_cost: float | None = None
    raw_mst_wirelength_mm: float | None = None
    airwire_crossings: int | None = None
    congestion_penalty: float | None = None
    placement_scr_path: Path | None = None

    # Stage 2: Staged placement apply & DRC gate
    placement_gate_passed: bool = False
    placement_drc_errors_delta: int = 0
    staged_placed_brd: Path | None = None

    # Stage 3: FreeRouting autorouting
    route_succeeded: bool = False
    freerouting_violations: int = 0
    freerouting_unrouted: int = 0
    route_elapsed_s: float = 0.0
    routed_scr_path: Path | None = None

    # Stage 4: Post-route EAGLE DRC & routing status
    staged_routed_brd: Path | None = None
    drc_error_count: int = 0
    drc_edge_warning_count: int = 0
    non_pour_unrouted_count: int = 0
    non_pour_unrouted_signals: list[str] = field(default_factory=list)
    pour_airwire_count: int = 0
    pour_airwire_breakdown: dict[str, int] = field(default_factory=dict)
    total_vias: int = 0
    total_routed_length_mm: float = 0.0

    # Stage 5: Visual render & diagnostics
    render_path: Path | None = None
    closed_loop_rank: int | None = None
    error_message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize outcome to a JSON-compatible dictionary."""
        d = asdict(self)
        for key in (
            "placement_scr_path",
            "staged_placed_brd",
            "routed_scr_path",
            "staged_routed_brd",
            "render_path",
        ):
            val = getattr(self, key)
            d[key] = str(val) if val is not None else None
        return d


@dataclass
class ExperimentResult:
    """Aggregated result of executing a full closed-loop experiment."""

    spec: ExperimentSpec
    output_dir: Path
    dru_used: Path | None
    pour_nets: list[str]
    baseline: CandidateOutcome | None
    candidates: list[CandidateOutcome]
    ranked_candidates: list[CandidateOutcome]
    winner: CandidateOutcome | None
    total_elapsed_s: float
    placer_rank1_won: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize full experiment result to a JSON-compatible dictionary."""
        return {
            "spec": self.spec.to_dict(),
            "output_dir": str(self.output_dir),
            "dru_used": str(self.dru_used) if self.dru_used is not None else None,
            "pour_nets": list(self.pour_nets),
            "total_elapsed_s": round(self.total_elapsed_s, 3),
            "placer_rank1_won": self.placer_rank1_won,
            "winner": self.winner.to_dict() if self.winner is not None else None,
            "baseline": self.baseline.to_dict() if self.baseline is not None else None,
            "ranked_candidates": [c.to_dict() for c in self.ranked_candidates],
        }
