"""Decoupled subprocess adapters for the three sibling EAGLE v6.6.0 plugins.

Each adapter communicates with its sibling plugin via subprocess JSON boundaries
so ``eagle6-workflow`` never imports sibling packages directly and never
couples virtual environments. Protocol classes (:class:`PlacerPort`,
:class:`EagleMcpPort`, :class:`FreeroutingPort`) enable deterministic unit
testing with mock adapters.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Protocol

from eagle6_workflow.models import ExperimentSpec, PlacementCandidate, ToolchainConfig


class AdapterError(RuntimeError):
    """Raised when an external sibling plugin invocation fails."""


class PlacerPort(Protocol):
    """Interface for generating multi-seed placement candidates."""

    def generate_candidates(
        self, spec: ExperimentSpec, output_dir: Path
    ) -> list[PlacementCandidate]:
        """Run ``eagle6-placer`` and return parsed candidates from the manifest."""


class EagleMcpPort(Protocol):
    """Interface for headless CadSoft EAGLE v6.6.0 validation, DRC, and rendering."""

    def get_pour_nets(self, brd_path: Path) -> list[str]:
        """Return signal names that own at least one copper polygon pour."""

    def validate_script(
        self,
        brd_path: Path,
        script_content: str,
        *,
        run_checks: bool = True,
        keep_staged: bool = True,
    ) -> dict[str, Any]:
        """Execute ``script_content`` on an isolated staged copy of ``brd_path``."""

    def run_drc(self, brd_path: Path, dru_path: Path | None = None) -> dict[str, Any]:
        """Run structured DRC against embedded or external ``.dru`` rules."""

    def get_routing_status(self, brd_path: Path) -> list[dict[str, Any]]:
        """Return per-signal routing metrics (length, vias, airwires)."""

    def render_board(
        self, brd_path: Path, *, preset: str = "all_copper", dpi: int = 200
    ) -> Path:
        """Render a copper PNG preview of ``brd_path`` and return its path."""


class FreeroutingPort(Protocol):
    """Interface for DRU recommendation and headless FreeRouting execution."""

    def suggest_dru(self, brd_path: Path, output_path: Path) -> dict[str, Any]:
        """Analyze fine-pitch geometry and emit an EAGLE v6.6.0-compliant ``.dru``."""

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
        """Route ``brd_path`` into ``output_scr`` and return the JSON report."""


class SubprocessPlacerAdapter:
    """Invokes the ``eagle6-placer`` CLI inside its isolated pyenv virtualenv."""

    def __init__(self, config: ToolchainConfig | None = None) -> None:
        self.config = config or ToolchainConfig()

    def generate_candidates(
        self, spec: ExperimentSpec, output_dir: Path
    ) -> list[PlacementCandidate]:
        output_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(self.config.placer_bin),
            spec.mode,
            str(spec.board_path),
            "--output-dir",
            str(output_dir),
            "--candidates",
            str(spec.candidates),
            "--seed",
            str(spec.seed),
            "--steps",
            str(spec.steps),
            "--keep-all-candidates",
            "--preview",
        ]
        if spec.displacement_weight is not None:
            cmd.extend(["--displacement-weight", str(spec.displacement_weight)])
        if spec.crossing_weight is not None:
            cmd.extend(["--crossing-weight", str(spec.crossing_weight)])
        if spec.congestion_weight is not None:
            cmd.extend(["--congestion-weight", str(spec.congestion_weight)])
        if spec.pour_net_weight is not None:
            cmd.extend(["--pour-net-weight", str(spec.pour_net_weight)])
        if spec.allow_mirror:
            cmd.append("--allow-mirror")
            if spec.allow_mirror_specs:
                cmd.extend(spec.allow_mirror_specs)
        if spec.restrict_mirror_specs:
            cmd.append("--restrict-mirror")
            cmd.extend(spec.restrict_mirror_specs)
        if spec.proximity_groups:
            for group in spec.proximity_groups:
                cmd.extend(["--proximity-group", ",".join(group)])

        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise AdapterError(
                f"eagle6-placer failed (rc={proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
            )

        manifest_path = output_dir / "candidates_manifest.json"
        if not manifest_path.is_file():
            raise AdapterError(f"Expected candidates_manifest.json at {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        return [
            PlacementCandidate.from_manifest_entry(item)
            for item in manifest.get("candidates", [])
        ]


class SubprocessEagleMcpAdapter:
    """Invokes ``eagle6-mcp`` Python APIs via its isolated pyenv interpreter."""

    def __init__(self, config: ToolchainConfig | None = None) -> None:
        self.config = config or ToolchainConfig()

    def _run_json_helper(self, code: str, payload: dict[str, Any]) -> Any:
        proc = subprocess.run(
            [str(self.config.eagle_mcp_python), "-c", code],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise AdapterError(
                f"eagle6-mcp helper failed (rc={proc.returncode}): {proc.stderr.strip()}"
            )
        return json.loads(proc.stdout)

    def get_pour_nets(self, brd_path: Path) -> list[str]:
        code = (
            "import json, sys\n"
            "from eagle6_mcp.parsers import BoardParser\n"
            "req = json.load(sys.stdin)\n"
            "brd = BoardParser.parse_file(req['brd_path'])\n"
            "pour = sorted(name for name, sig in brd.signals.items() if sig.polygons)\n"
            "print(json.dumps(pour))\n"
        )
        return list(self._run_json_helper(code, {"brd_path": str(brd_path)}))

    def validate_script(
        self,
        brd_path: Path,
        script_content: str,
        *,
        run_checks: bool = True,
        keep_staged: bool = True,
    ) -> dict[str, Any]:
        code = (
            "import json, sys\n"
            "from eagle6_mcp.config import DEFAULT_CONFIG\n"
            "from eagle6_mcp.scripts import ScriptValidator\n"
            "req = json.load(sys.stdin)\n"
            "val = ScriptValidator(DEFAULT_CONFIG)\n"
            "res = val.validate(\n"
            "    project_path=req['brd_path'],\n"
            "    script_content=req['script_content'],\n"
            "    run_checks=req['run_checks'],\n"
            "    keep_staged=req['keep_staged'],\n"
            ")\n"
            "print(json.dumps(res))\n"
        )
        return dict(
            self._run_json_helper(
                code,
                {
                    "brd_path": str(brd_path),
                    "script_content": script_content,
                    "run_checks": run_checks,
                    "keep_staged": keep_staged,
                },
            )
        )

    def run_drc(self, brd_path: Path, dru_path: Path | None = None) -> dict[str, Any]:
        code = (
            "import json, sys\n"
            "from eagle6_mcp.analyzers import ErcDrcAnalyzer\n"
            "from eagle6_mcp.parsers import BoardParser, DruParser\n"
            "req = json.load(sys.stdin)\n"
            "brd = BoardParser.parse_file(req['brd_path'])\n"
            "dru = DruParser.parse_file(req['dru_path']) if req.get('dru_path') else None\n"
            "res = ErcDrcAnalyzer.run_drc(brd, override_dru=dru)\n"
            "print(json.dumps(res))\n"
        )
        return dict(
            self._run_json_helper(
                code,
                {
                    "brd_path": str(brd_path),
                    "dru_path": str(dru_path) if dru_path is not None else None,
                },
            )
        )

    def get_routing_status(self, brd_path: Path) -> list[dict[str, Any]]:
        code = (
            "import json, sys\n"
            "from eagle6_mcp.analyzers import BoardAnalyzer\n"
            "from eagle6_mcp.parsers import BoardParser\n"
            "req = json.load(sys.stdin)\n"
            "brd = BoardParser.parse_file(req['brd_path'])\n"
            "res = BoardAnalyzer(brd).routing_status(unrouted_only=False)\n"
            "print(json.dumps(res))\n"
        )
        return list(self._run_json_helper(code, {"brd_path": str(brd_path)}))

    def render_board(
        self, brd_path: Path, *, preset: str = "all_copper", dpi: int = 200
    ) -> Path:
        code = (
            "import json, sys\n"
            "from eagle6_mcp.config import DEFAULT_CONFIG\n"
            "from eagle6_mcp.runner import EagleRunner\n"
            "req = json.load(sys.stdin)\n"
            "out = EagleRunner(DEFAULT_CONFIG).render_board(\n"
            "    req['brd_path'], preset=req['preset'], dpi=req['dpi']\n"
            ")\n"
            "print(json.dumps({'path': str(out)}))\n"
        )
        data = self._run_json_helper(
            code, {"brd_path": str(brd_path), "preset": preset, "dpi": dpi}
        )
        return Path(data["path"])


class SubprocessFreeroutingAdapter:
    """Invokes the ``eagle6-freerouting`` CLI inside its isolated pyenv virtualenv."""

    def __init__(self, config: ToolchainConfig | None = None) -> None:
        self.config = config or ToolchainConfig()

    def suggest_dru(self, brd_path: Path, output_path: Path) -> dict[str, Any]:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(self.config.freerouting_bin),
            "suggest-dru",
            str(brd_path),
            "-o",
            str(output_path),
            "--json",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise AdapterError(
                f"eagle6-freerouting suggest-dru failed (rc={proc.returncode}): "
                f"{proc.stderr.strip() or proc.stdout.strip()}"
            )
        return dict(json.loads(proc.stdout))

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
        # Each candidate gets its own directory so .dsn/.ses/_report.json never collide.
        output_scr.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(self.config.freerouting_bin),
            "route",
            str(brd_path),
            "-o",
            str(output_scr),
            "--max-passes",
            str(max_passes),
            "--timeout",
            str(timeout_s),
            "--json",
        ]
        if dru_path is not None:
            cmd.extend(["--dru", str(dru_path)])
        if profile:
            cmd.extend(["--profile", profile])

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout_s + 60.0,
        )
        if proc.returncode != 0:
            raise AdapterError(
                f"eagle6-freerouting route failed (rc={proc.returncode}): "
                f"{proc.stderr.strip() or proc.stdout.strip()}"
            )
        return dict(json.loads(proc.stdout))
