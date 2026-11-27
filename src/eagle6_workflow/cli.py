"""Command-line interface for running closed-loop YAML experiment suites."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import yaml

from eagle6_workflow.models import ExperimentSpec
from eagle6_workflow.pipeline import ClosedLoopPipeline


def load_experiments_yaml(path: Path) -> list[ExperimentSpec]:
    """Parse an ``experiments.yaml`` file into a list of :class:`ExperimentSpec`."""
    resolved = path.expanduser().resolve()
    raw: dict[str, Any] = yaml.safe_load(resolved.read_text(encoding="utf-8")) or {}
    defaults: dict[str, Any] = dict(raw.get("defaults") or {})
    entries = raw.get("experiments") or []
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"No 'experiments' list found in {resolved}")

    specs: list[ExperimentSpec] = []
    for entry in entries:
        merged = {**defaults, **entry}
        specs.append(ExperimentSpec.from_dict(merged, base_dir=resolved.parent))
    return specs


def build_parser() -> argparse.ArgumentParser:
    """Construct the ``eagle6-workflow`` argument parser."""
    parser = argparse.ArgumentParser(
        prog="eagle6-workflow",
        description="Run reproducible 3-plugin closed-loop EAGLE v6.6.0 PCB experiments.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Execute experiments defined in a YAML file")
    run_p.add_argument("config", type=Path, help="Path to experiments YAML file")
    run_p.add_argument(
        "--experiment",
        "-e",
        action="append",
        dest="names",
        help="Run only named experiment(s) (repeatable)",
    )
    run_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate YAML and print resolved experiment specs without running",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning POSIX exit code."""
    args = build_parser().parse_args(argv)
    if args.command == "run":
        specs = load_experiments_yaml(args.config)
        if args.names:
            wanted = set(args.names)
            specs = [s for s in specs if s.name in wanted]
            if not specs:
                print(f"No matching experiments found for {sorted(wanted)}", file=sys.stderr)
                return 2

        if args.dry_run:
            for spec in specs:
                print(
                    f"[dry-run] {spec.name}: mode={spec.mode} candidates={spec.candidates} "
                    f"dru_mode={spec.dru_mode} board={spec.board_path}"
                )
            return 0

        pipeline = ClosedLoopPipeline()
        for spec in specs:
            print(f"=== Running closed-loop experiment: {spec.name} ===")
            result = pipeline.run(spec)
            winner_label = result.winner.label if result.winner else "NONE"
            print(
                f"Finished {spec.name} in {result.total_elapsed_s:.1f}s | "
                f"winner={winner_label} | placer_rank1_won={result.placer_rank1_won} | "
                f"summary={result.output_dir / 'summary.md'}"
            )
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
