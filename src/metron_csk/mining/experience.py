"""Layer K5 experience tracking: agent trace ingestion and method confidence stats (M7)."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping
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
