"""Layer K5 experience tracking: agent trace ingestion and method confidence stats (M7)."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class MethodStats:
    method_id: str
    runs: int
    successes: int
    success_rate: float
    wilson_lower_bound: float
    avg_duration_ms: float
    confidence_tier: str


def _wilson_lower_bound(successes: int, total: int, z: float = 1.96) -> float:
    if total == 0:
        return 0.0
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = p + (z * z) / (2.0 * total)
    margin = z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)
    return max(0.0, round((center - margin) / denom, 4))


class K5ConfidenceTracker:
    """Ingests agent execution traces (with plan_id) and computes K5 method confidence."""

    def __init__(self) -> None:
        self._records: dict[str, list[dict[str, Any]]] = defaultdict(list)

    def ingest_agent_trace(self, trace: Mapping[str, Any]) -> None:
        method_id = str(trace["method_id"])
        self._records[method_id].append(
            {
                "plan_id": str(trace["plan_id"]),
                "session_id": str(trace.get("session_id", "")),
                "completed": bool(trace["completed"]),
                "duration_ms": float(trace.get("duration_ms", 0.0)),
                "blocking_events": int(trace.get("blocking_events", 0)),
            }
        )

    def compute_stats(self, method_id: str) -> MethodStats:
        recs = self._records.get(method_id, [])
        runs = len(recs)
        if runs == 0:
            return MethodStats(
                method_id=method_id,
                runs=0,
                successes=0,
                success_rate=0.0,
                wilson_lower_bound=0.0,
                avg_duration_ms=0.0,
                confidence_tier="unobserved",
            )
        successes = sum(1 for r in recs if r["completed"])
        rate = round(successes / runs, 4)
        lb = _wilson_lower_bound(successes, runs)
        avg_dur = round(sum(r["duration_ms"] for r in recs) / runs, 2)
        if runs >= 5 and lb >= 0.65:
            tier = "high"
        elif runs >= 2 and rate >= 0.5:
            tier = "medium"
        else:
            tier = "low"
        return MethodStats(
            method_id=method_id,
            runs=runs,
            successes=successes,
            success_rate=rate,
            wilson_lower_bound=lb,
            avg_duration_ms=avg_dur,
            confidence_tier=tier,
        )


# --- plan vs execution, revision proposals and promotion (roadmap MP9) -------------------------


@dataclass(frozen=True, slots=True)
class Divergence:
    """How one execution departed from the plan it followed."""

    plan_id: str
    omitted: tuple[str, ...]  # planned and never executed
    unplanned: tuple[str, ...]  # executed and not planned
    reordered: bool

    @property
    def is_empty(self) -> bool:
        return not (self.omitted or self.unplanned or self.reordered)


def compare_plan_to_execution(
    plan_id: str, planned_tools: Sequence[str], executed_tools: Sequence[str]
) -> Divergence:
    planned, executed = list(planned_tools), list(executed_tools)
    omitted = tuple(t for t in planned if t not in executed)
    unplanned = tuple(dict.fromkeys(t for t in executed if t not in planned))
    common_planned = [t for t in planned if t in executed]
    common_executed = [t for t in executed if t in planned]
    return Divergence(plan_id, omitted, unplanned, common_planned != common_executed)


@dataclass(frozen=True, slots=True)
class RevisionProposal:
    method_id: str
    kind: str  # make_optional | add_step | review_order
    tool: str | None
    runs: int
    occurrences: int


def propose_revisions(
    method_id: str, divergences: Sequence[Divergence], *, min_runs: int = 5, min_ratio: float = 0.3
) -> list[RevisionProposal]:
    """Recurring departures from the plan become proposals. They are never applied: versions are immutable."""
    n = len(divergences)
    if n < min_runs:
        return []
    omitted: Counter[str] = Counter(t for d in divergences for t in d.omitted)
    unplanned: Counter[str] = Counter(t for d in divergences for t in d.unplanned)
    out = [
        RevisionProposal(method_id, "make_optional", t, n, c)
        for t, c in sorted(omitted.items())
        if c / n >= min_ratio
    ]
    out += [
        RevisionProposal(method_id, "add_step", t, n, c)
        for t, c in sorted(unplanned.items())
        if c / n >= min_ratio
    ]
    reordered = sum(1 for d in divergences if d.reordered)
    if reordered / n >= min_ratio:
        out.append(RevisionProposal(method_id, "review_order", None, n, reordered))
    return out


def promotion_decision(
    stats: MethodStats,
    *,
    verified_successes: int,
    current_origin: str,
    min_runs: int = 5,
    min_lower_bound: float = 0.65,
) -> str | None:
    """Origin a method should move to, or ``None`` to stay.

    ``curated`` (or ``mined``) becomes ``agent_validated`` only when enough runs succeeded **and** those
    successes were verified by the acceptance rules, not merely reported as completed (design 10.5).
    """
    if current_origin == "agent_validated":
        return None
    if stats.runs < min_runs or verified_successes < min_runs:
        return None
    if _wilson_lower_bound(verified_successes, stats.runs) < min_lower_bound:
        return None
    return "agent_validated"


# --- from recorded executions to a review of the method (roadmap MP9) --------------------------


@dataclass(frozen=True, slots=True)
class MethodRun:
    """One execution of a published method, as recorded in ``csk_runtime`` (plan + step runs + outcome)."""

    plan_id: str
    method_id: str
    method_version: str
    final_status: str  # completed | failed | abandoned
    planned_tools: tuple[str, ...]
    executed_tools: tuple[str, ...]
    verified: bool  # the acceptance rules passed; "completed" alone is not verification
    duration_ms: float = 0.0

    @property
    def completed(self) -> bool:
        return self.final_status == "completed"


@dataclass(frozen=True, slots=True)
class MethodReview:
    method_id: str
    stats: MethodStats
    verified_successes: int
    divergences: tuple[Divergence, ...]
    proposals: tuple[RevisionProposal, ...]
    promote_to: str | None


def review_method(
    method_id: str,
    runs: Sequence[MethodRun],
    *,
    current_origin: str,
    min_runs: int = 5,
) -> MethodReview:
    """Confidence, divergences, revision proposals and promotion for one method, from its recorded runs.

    Only runs of ``method_id`` count. Nothing is changed: the result is a recommendation, because published
    versions are immutable and a new version is a human decision.
    """
    own = [r for r in runs if r.method_id == method_id]
    tracker = K5ConfidenceTracker()
    for r in own:
        tracker.ingest_agent_trace(
            {
                "plan_id": r.plan_id,
                "method_id": method_id,
                "completed": r.completed,
                "duration_ms": r.duration_ms,
            }
        )
    stats = tracker.compute_stats(method_id)
    verified = sum(1 for r in own if r.completed and r.verified)
    divergences = tuple(
        compare_plan_to_execution(r.plan_id, r.planned_tools, r.executed_tools)
        for r in own
        if r.executed_tools
    )
    return MethodReview(
        method_id=method_id,
        stats=stats,
        verified_successes=verified,
        divergences=divergences,
        proposals=tuple(propose_revisions(method_id, divergences, min_runs=min_runs)),
        promote_to=promotion_decision(
            stats, verified_successes=verified, current_origin=current_origin, min_runs=min_runs
        ),
    )
