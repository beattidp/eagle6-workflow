"""JSON and GitHub-flavored Markdown report writers for closed-loop experiments."""

from __future__ import annotations

import json
from pathlib import Path

from eagle6_workflow.models import CandidateOutcome, ExperimentResult


class ReportWriter:
    """Persists ``results.json`` and ``summary.md`` for an :class:`ExperimentResult`."""

    @classmethod
    def write_all(cls, result: ExperimentResult) -> tuple[Path, Path]:
        """Write both ``results.json`` and ``summary.md`` inside ``result.output_dir``."""
        json_path = result.output_dir / "results.json"
        md_path = result.output_dir / "summary.md"
        json_path.write_text(
            json.dumps(result.to_dict(), indent=2) + "\n",
            encoding="utf-8",
        )
        md_path.write_text(cls.render_markdown(result), encoding="utf-8")
        return json_path, md_path

    @classmethod
    def render_markdown(cls, result: ExperimentResult) -> str:
        """Render a concise GitHub-flavored Markdown comparison report."""
        spec = result.spec
        lines: list[str] = [
            f"# Closed-Loop Experiment Summary: `{spec.name}`",
            "",
            f"- **Source Board:** `{spec.board_path}`",
            f"- **Mode:** `{spec.mode}` (`candidates={spec.candidates}`, `seed={spec.seed}`, `allow_mirror={spec.allow_mirror}`)",
            f"- **DRU:** `{result.dru_used}` (`dru_mode={spec.dru_mode}`)"
            if result.dru_used is not None
            else f"- **DRU:** embedded (`dru_mode={spec.dru_mode}`)",
            f"- **Copper Pour Nets Detected:** {', '.join(f'`{n}`' for n in result.pour_nets) or 'none'}",
            f"- **Total Wall Time:** `{result.total_elapsed_s:.1f} s`",
            f"- **Placer Rank #1 Won Closed-Loop?:** `{result.placer_rank1_won}`",
            "",
            "## Ranked Candidates",
            "",
            "| CL Rank | Label | Placer Rank | Placer Cost | FR Viols | DRC Errs | Edge Warns | Non-Pour Airwires | Pour Airwires | Vias | Length (mm) | Route Time (s) |",
            "| :---: | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]

        rows: list[CandidateOutcome] = []
        if result.baseline is not None:
            rows.append(result.baseline)
        rows.extend(result.ranked_candidates)

        for row in rows:
            cl_rank = "Base" if row.is_baseline else f"#{row.closed_loop_rank}"
            p_rank = "-" if row.placer_rank is None else f"#{row.placer_rank}"
            p_cost = "-" if row.placer_total_cost is None else f"{row.placer_total_cost:.2f}"
            if not row.placement_gate_passed:
                lines.append(
                    f"| {cl_rank} | `{row.label}` | {p_rank} | {p_cost} | FAIL (placement gate) | - | - | - | - | - | - | - |"
                )
                continue
            if not row.route_succeeded:
                lines.append(
                    f"| {cl_rank} | `{row.label}` | {p_rank} | {p_cost} | FAIL (routing) | - | - | - | - | - | - | - |"
                )
                continue
            non_pour_str = (
                f"{row.non_pour_unrouted_count} ({', '.join(row.non_pour_unrouted_signals)})"
                if row.non_pour_unrouted_signals
                else "0"
            )
            lines.append(
                f"| {cl_rank} | `{row.label}` | {p_rank} | {p_cost} | "
                f"{row.freerouting_violations} | {row.drc_error_count} | {row.drc_edge_warning_count} | "
                f"{non_pour_str} | {row.pour_airwire_count} | {row.total_vias} | "
                f"{row.total_routed_length_mm:.2f} | {row.route_elapsed_s:.1f} |"
            )

        lines.append("")
        if result.winner is not None:
            w = result.winner
            lines.extend(
                [
                    f"## Winning Bundle (`{w.label}`, Placer Rank `#{w.placer_rank}`)",
                    "",
                    "Run inside CadSoft EAGLE v6.6.0 GUI (with full Undo support):",
                    "```eagle",
                    f"SCRIPT '{w.placement_scr_path}';",
                    f"SCRIPT '{w.routed_scr_path}';",
                    "RATSNEST;",
                    "```",
                ]
            )
            if w.render_path is not None:
                lines.extend(["", f"![Winner Copper Render]({w.render_path.name})"])
        else:
            lines.append("## Result: No candidate passed both placement and routing gates.")

        lines.append("")
        return "\n".join(lines)
