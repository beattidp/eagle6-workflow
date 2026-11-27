"""Lexicographical closed-loop candidate ranking (hard gates first, then quality).

Implements the ranking hierarchy validated empirically on ``prpp-mcu_scattered.brd``:
1. Placement DRC gate passed (disqualifies broken placements)
2. FreeRouting completed cleanly (disqualifies timeouts/crashes)
3. Zero CadSoft EAGLE v6.6.0 DRC errors
4. Zero FreeRouting design-rule violations
5. Fewest non-pour unrouted signal airwires (100% signal completion priority)
6. Fewest board-edge clearance warnings (``DRC_COPPER_DIMENSION``)
7. Fewest remaining copper-pour net airwires (e.g. ``GND`` / ``VMOT``)
8. Fewest total vias (manufacturing reliability & fab cost)
9. Shortest total routed copper trace length (mm)
10. Tie-breaker: lowest ``eagle6-placer`` proxy cost
"""

from __future__ import annotations

import math

from eagle6_workflow.models import CandidateOutcome


class CandidateRanker:
    """Ranks :class:`CandidateOutcome` objects lexicographically."""

    @staticmethod
    def sort_key(outcome: CandidateOutcome) -> tuple[Any, ...]:
        """Return a comparable tuple where smaller values represent better outcomes."""
        placer_cost = (
            outcome.placer_total_cost
            if outcome.placer_total_cost is not None
            else math.inf
        )
        return (
            0 if outcome.placement_gate_passed else 1,
            0 if outcome.route_succeeded else 1,
            outcome.drc_error_count,
            outcome.freerouting_violations,
            outcome.non_pour_unrouted_count,
            outcome.drc_edge_warning_count,
            outcome.pour_airwire_count,
            outcome.total_vias,
            round(outcome.total_routed_length_mm, 3),
            round(placer_cost, 4),
        )

    @classmethod
    def rank(cls, outcomes: list[CandidateOutcome]) -> list[CandidateOutcome]:
        """Return a new list of outcomes sorted best-first and assign ``closed_loop_rank``."""
        ranked = sorted(outcomes, key=cls.sort_key)
        for idx, outcome in enumerate(ranked, start=1):
            outcome.closed_loop_rank = idx
        return ranked

    @classmethod
    def select_winner(cls, ranked: list[CandidateOutcome]) -> CandidateOutcome | None:
        """Return the top-ranked candidate that passed placement and routing gates."""
        for candidate in ranked:
            if candidate.placement_gate_passed and candidate.route_succeeded:
                return candidate
        return None


# Keep typing import clean without circular issues
from typing import Any  # noqa: E402
