"""K5 experience in PostgreSQL: record runs and outcomes, read them back, store revision proposals (MP9).

Plain SQL over a psycopg cursor, no ORM. The service role may only INSERT into ``csk_runtime`` (ADR, design
14): every function here inserts, and a second report of the same fact is ignored, not overwritten.
The caller owns the transaction and, where row security applies, the security context.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from psycopg import Cursor
from psycopg.types.json import Jsonb

from metron_csk.mining.experience import MethodReview, MethodRun
from metron_csk.mining.outcomes import RuntimeRows

ACCEPTANCE_VALUES = ("passed", "failed", "not_applicable")


@dataclass(frozen=True, slots=True)
class IngestReport:
    outcomes_written: int
    step_runs_written: int
    unknown_plans: tuple[str, ...]  # plan ids the database does not have: their rows were not written
    already_reported: int  # outcomes that were already there and were left as they were


def record_runtime_rows(cur: Cursor[Any], rows: RuntimeRows) -> IngestReport:
    """Insert outcomes and step runs for plans the database knows. Unknown plans are reported, not guessed."""
    wanted = sorted({r.plan_id for r in rows.outcomes} | {r.plan_id for r in rows.step_runs})
    known: set[str] = set()
    if wanted:
        cur.execute("SELECT plan_id::text FROM csk_runtime.plans WHERE plan_id = ANY(%s::uuid[])", (wanted,))
        known = {str(r[0]) for r in cur.fetchall()}
    unknown = tuple(p for p in wanted if p not in known)

    written_steps = 0
    for s in rows.step_runs:
        if s.plan_id not in known:
            continue
        if s.acceptance_result is not None and s.acceptance_result not in ACCEPTANCE_VALUES:
            raise ValueError(
                f"acceptance_result must be one of {ACCEPTANCE_VALUES}, not {s.acceptance_result!r}"
            )
        cur.execute(
            """
            INSERT INTO csk_runtime.step_runs
              (plan_id, step_id, attempt, capability_id, args, state_after, acceptance_result, started_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s::timestamptz)
            ON CONFLICT (plan_id, step_id, attempt) DO NOTHING
            """,
            (
                s.plan_id,
                s.step_id,
                s.attempt,
                s.capability_id,
                Jsonb(dict(s.args)),
                Jsonb(dict(s.state_after)),
                s.acceptance_result,
                s.started_at,
            ),
        )
        written_steps += cur.rowcount

    written_outcomes = already = 0
    for o in rows.outcomes:
        if o.plan_id not in known:
            continue
        cur.execute(
            """
            INSERT INTO csk_runtime.outcomes (plan_id, final_status, quality)
            VALUES (%s, %s, %s)
            ON CONFLICT (plan_id) DO NOTHING
            """,
            (o.plan_id, o.final_status, Jsonb(dict(o.quality))),
        )
        if cur.rowcount:
            written_outcomes += 1
        else:
            already += 1
    return IngestReport(written_outcomes, written_steps, unknown, already)


def fetch_method_runs(
    cur: Cursor[Any], method_id: str, *, method_version: str | None = None
) -> list[MethodRun]:
    """Executions of a method that reported an outcome, oldest first.

    ``verified`` is true when the run completed, every step that reported an acceptance verdict passed and at
    least one did. A run whose steps never reported acceptance is *not* verified.
    """
    cur.execute(
        """
        SELECT p.plan_id::text, p.method_id, p.method_version, o.final_status, p.plan
        FROM csk_runtime.plans p
        JOIN csk_runtime.outcomes o USING (plan_id)
        WHERE p.method_id = %s AND (%s::text IS NULL OR p.method_version = %s)
        ORDER BY o.reported_at, p.plan_id
        """,
        (method_id, method_version, method_version),
    )
    plans = cur.fetchall()
    if not plans:
        return []
    ids = [str(r[0]) for r in plans]
    cur.execute(
        """
        SELECT s.plan_id::text, c.tool_name, s.acceptance_result,
               EXTRACT(EPOCH FROM (s.ended_at - s.started_at)) * 1000
        FROM csk_runtime.step_runs s
        LEFT JOIN LATERAL (
          SELECT tool_name FROM csk_logic.capabilities
          WHERE entity_id = s.capability_id
          ORDER BY version DESC LIMIT 1
        ) c ON true
        WHERE s.plan_id = ANY(%s::uuid[])
        ORDER BY s.plan_id, s.started_at, s.step_id, s.attempt
        """,
        (ids,),
    )
    by_plan: dict[str, list[tuple[str | None, str | None, float | None]]] = defaultdict(list)
    for plan_id, tool, acceptance, ms in cur.fetchall():
        by_plan[str(plan_id)].append((tool, acceptance, None if ms is None else float(ms)))

    runs: list[MethodRun] = []
    for plan_id, mid, version, status, plan in plans:
        steps = by_plan.get(str(plan_id), [])
        verdicts = [a for _, a, _ in steps if a is not None]
        planned = tuple(
            t for st in (plan or []) if isinstance(st, dict) for t in (st.get("tool_names") or [])[:1]
        )
        runs.append(
            MethodRun(
                plan_id=str(plan_id),
                method_id=str(mid),
                method_version=str(version),
                final_status=str(status),
                planned_tools=planned,
                executed_tools=tuple(t for t, _, _ in steps if t),
                verified=bool(verdicts)
                and all(v in {"passed", "not_applicable"} for v in verdicts)
                and "passed" in verdicts,
                duration_ms=sum(ms for _, _, ms in steps if ms is not None),
            )
        )
    return runs


def record_revision_proposals(cur: Cursor[Any], review: MethodReview, method_version: str) -> int:
    """Store the proposals of a review. Repeating the same analysis adds nothing."""
    n = 0
    for p in review.proposals:
        cur.execute(
            """
            INSERT INTO csk_runtime.revision_proposals
              (method_id, method_version, kind, tool, runs, occurrences)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            """,
            (p.method_id, method_version, p.kind, p.tool, p.runs, p.occurrences),
        )
        n += cur.rowcount
    return n


def review_stored_method(
    cur: Cursor[Any],
    method_id: str,
    *,
    method_version: str,
    current_origin: str,
    min_runs: int = 5,
    persist_proposals: bool = True,
) -> MethodReview:
    """Read the runs of one version, review them and (by default) store the resulting proposals."""
    from metron_csk.mining.experience import review_method

    runs: Sequence[MethodRun] = fetch_method_runs(cur, method_id, method_version=method_version)
    review = review_method(method_id, runs, current_origin=current_origin, min_runs=min_runs)
    if persist_proposals:
        record_revision_proposals(cur, review, method_version)
    return review
