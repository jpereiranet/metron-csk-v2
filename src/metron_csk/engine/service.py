"""Core Metron CSK v2 knowledge, planning, verification, and diagnostic engine (M6).

The tools are grouped by concern in the sibling modules; :class:`MetronEngine` offers them all.
"""

from __future__ import annotations

from metron_csk.engine.acting import ActingTools
from metron_csk.engine.catalog import CatalogTools
from metron_csk.engine.evaluation import EvaluationTools
from metron_csk.engine.planning import PlanningTools
from metron_csk.engine.sessions import SessionTools


class MetronEngine(SessionTools, PlanningTools, EvaluationTools, ActingTools, CatalogTools):
    """The service behind every MCP and HTTP tool."""
