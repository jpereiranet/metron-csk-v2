"""Turn mined episodes into ``csk_runtime`` rows (step runs and outcomes) (roadmap MP9).

Pure: it builds the rows and says what it could not use. Writing them is ``store.experience``.

An episode becomes rows only when it belongs to a Metron plan: its ``plan_id`` must be a UUID (the plans
Metron issues are). Synthetic or application-local ids are reported as skipped, never coerced.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from metron_csk.mining.episodes import Episode

FINAL_STATUS = {"success": "completed", "failure": "failed", "abandoned": "abandoned"}


@dataclass(frozen=True, slots=True)
class StepRunRow:
    plan_id: str
    step_id: str
    attempt: int
    capability_id: str
    args: Mapping[str, Any]
    state_after: Mapping[str, Any]
    started_at: str
    acceptance_result: str | None = None


@dataclass(frozen=True, slots=True)
class OutcomeRow:
    plan_id: str
    final_status: str
    quality: Mapping[str, float]


@dataclass(frozen=True, slots=True)
class RuntimeRows:
    outcomes: tuple[OutcomeRow, ...]
    step_runs: tuple[StepRunRow, ...]
    skipped: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # reason -> episode keys


def _plan_uuid(episode: Episode) -> str | None:
    for st in episode.steps:
        if st.event.plan_id:
            try:
                return str(uuid.UUID(str(st.event.plan_id)))
            except ValueError:
                return None
    return None


def runtime_rows_from_episodes(episodes: Sequence[Episode], *, cap_by_tool: Mapping[str, str]) -> RuntimeRows:
    """Outcome and step-run rows for the episodes that belong to a Metron plan.

    Skipped, with the reason: ``no_plan_uuid`` (no plan or not a UUID), ``no_declared_outcome`` (the capture
    did not say how it ended), ``no_timestamp`` (step runs need a start time; the outcome is still kept).
    """
    outcomes: list[OutcomeRow] = []
    steps: list[StepRunRow] = []
    skipped: dict[str, list[str]] = {}
    seen: set[str] = set()
    for ep in episodes:
        plan_id = _plan_uuid(ep)
        if plan_id is None:
            skipped.setdefault("no_plan_uuid", []).append(ep.key)
            continue
        if ep.outcome not in FINAL_STATUS:
            skipped.setdefault("no_declared_outcome", []).append(ep.key)
            continue
        if plan_id in seen:  # one outcome per plan; the first declared one wins
            continue
        seen.add(plan_id)
        outcomes.append(OutcomeRow(plan_id, FINAL_STATUS[ep.outcome], dict(ep.metrics)))
        if not all(st.event.timestamp for st in ep.steps):
            skipped.setdefault("no_timestamp", []).append(ep.key)
            continue
        for i, st in enumerate(ep.steps, 1):
            cap = cap_by_tool.get(st.tool)
            if cap is None or st.event.timestamp is None:
                continue
            steps.append(
                StepRunRow(
                    plan_id=plan_id,
                    step_id=f"t_{i:02d}_{st.tool}",
                    attempt=1,
                    capability_id=cap,
                    args=dict(st.event.effective_arguments or st.event.arguments),
                    state_after=dict(st.event.state_after),
                    started_at=st.event.timestamp,
                    acceptance_result=st.event.acceptance_result,
                )
            )
    return RuntimeRows(tuple(outcomes), tuple(steps), {k: tuple(v) for k, v in skipped.items()})
