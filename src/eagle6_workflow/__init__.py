"""Closed-loop CadSoft EAGLE v6.6.0 PCB workflow orchestration harness.

Chains three decoupled sibling plugins without ever mutating source ``.brd``
or ``.sch`` files:
1. ``eagle6-placer`` — multi-seed component placement candidate generation.
2. ``eagle6-mcp`` — isolated staged ``.scr`` dry-run apply, DRC, routing
   metrics, and copper rendering via headless CadSoft EAGLE v6.6.0.
3. ``eagle6-freerouting`` — DRU advisor and headless FreeRouting autorouting.
"""

from __future__ import annotations

__version__ = "0.1.0"

from eagle6_workflow.models import (
    CandidateOutcome,
    ExperimentResult,
    ExperimentSpec,
    PlacementCandidate,
    ToolchainConfig,
)
from eagle6_workflow.pipeline import ClosedLoopPipeline
from eagle6_workflow.ranking import CandidateRanker
from eagle6_workflow.reporting import ReportWriter

__all__ = [
    "__version__",
    "CandidateOutcome",
    "CandidateRanker",
    "ClosedLoopPipeline",
    "ExperimentResult",
    "ExperimentSpec",
    "PlacementCandidate",
    "ReportWriter",
    "ToolchainConfig",
]
