"""MP9: runtime rows from traces, method review, and their persistence.

Two layers. The first runs everywhere: rows built from episodes, the review of recorded runs, and the SQL
helpers driven through a scripted cursor (placeholders, parameters, branching, reporting). The second
(``pg_*``) runs the same functions against PostgreSQL and is skipped when no database is configured; see
``tests/test_store_postgres.py`` for how one is selected.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from copy import deepcopy
from typing import Any

import psycopg
import pytest

from metron_csk.mining import Episode, ingest_trace_events, segment_episodes
from metron_csk.mining.experience import MethodRun, review_method
from metron_csk.mining.outcomes import OutcomeRow, RuntimeRows, StepRunRow, runtime_rows_from_episodes
from metron_csk.store.experience import (
    fetch_method_runs,
    record_runtime_rows,
    review_stored_method,
)
from metron_csk.store.exposure import ExposureContext, apply_db_security_context
from metron_csk.store.migrate import apply_migrations, reset_database_schemas
from metron_csk.store.publisher import publish_release
from tests.test_store_postgres import pg_conn  # noqa: F401  (fixture)
from tests.test_store_validation import build_valid_production_bundle

PLAN = str(uuid.UUID(int=1))
TOOL = "load_stage_01_image"
CAPS = {TOOL: "CAP-000001"}


def _episodes(events: list[dict[str, Any]]) -> list[Episode]:
    return segment_episodes(ingest_trace_events(events))


def _event(seq: int, session: str, **ext: Any) -> dict[str, Any]:
    return {
        "sequence": seq,
        "session_id": session,
        "event_type": "operation.completed",
        "operation": f"camera_calibration.mcp.{TOOL}",
        "extensions": {"csk_m7": {"tool_name": TOOL, **ext}},
        "state_after": {"raw_loaded": True},
    }


# --- rows built from episodes ------------------------------------------------------------------


def test_an_episode_of_a_metron_plan_becomes_an_outcome_and_step_runs() -> None:
    eps = _episodes(
        [
            _event(
                1,
                "S",
                plan_id=PLAN,
                timestamp="2026-12-17T10:00:00+00:00",
                goal_outcome="success",
                metrics={"cv": 2.5},
                acceptance_result="passed",
            )
        ]
    )
    rows = runtime_rows_from_episodes(eps, cap_by_tool=CAPS)
    assert rows.outcomes == (OutcomeRow(PLAN, "completed", {"cv": 2.5}),)
    (step,) = rows.step_runs
    assert (step.plan_id, step.capability_id, step.acceptance_result) == (PLAN, "CAP-000001", "passed")
    assert rows.skipped == {}


@pytest.mark.parametrize(
    ("ext", "reason"),
    [
        ({"plan_id": "PLN-SYN-001", "goal_outcome": "success"}, "no_plan_uuid"),
        ({"goal_outcome": "success"}, "no_plan_uuid"),
        ({"plan_id": PLAN}, "no_declared_outcome"),
    ],
)
def test_what_cannot_become_rows_is_reported_and_never_coerced(ext: dict[str, Any], reason: str) -> None:
    rows = runtime_rows_from_episodes(_episodes([_event(1, "S", **ext)]), cap_by_tool=CAPS)
    assert rows.outcomes == () and rows.step_runs == ()
    assert list(rows.skipped) == [reason]


def test_without_timestamps_the_outcome_is_kept_and_the_step_runs_are_not() -> None:
    rows = runtime_rows_from_episodes(
        _episodes([_event(1, "S", plan_id=PLAN, goal_outcome="failure")]), cap_by_tool=CAPS
    )
    assert [o.final_status for o in rows.outcomes] == ["failed"]
    assert rows.step_runs == ()
    assert list(rows.skipped) == ["no_timestamp"]


def test_the_synthetic_corpus_yields_no_runtime_rows() -> None:
    from benchmarks.mining_suite import CORPUS

    eps = segment_episodes(ingest_trace_events(CORPUS))
    rows = runtime_rows_from_episodes(eps, cap_by_tool={})
    assert rows.outcomes == () and rows.step_runs == ()
    assert len(rows.skipped["no_plan_uuid"]) == len(eps)


# --- review of recorded runs -------------------------------------------------------------------


def _run(
    i: int, *, status: str = "completed", verified: bool = True, executed: Sequence[str] = ("a", "b", "c")
) -> MethodRun:
    return MethodRun(f"P{i}", "MTH-1", "1.0.0", status, ("a", "b", "c"), tuple(executed), verified, 100.0)


def test_review_promotes_only_when_successes_are_verified() -> None:
    assert (
        review_method("MTH-1", [_run(i) for i in range(8)], current_origin="curated").promote_to
        == "agent_validated"
    )
    unverified = [_run(i, verified=False) for i in range(8)]
    assert review_method("MTH-1", unverified, current_origin="curated").promote_to is None
    assert review_method("MTH-1", [_run(i) for i in range(3)], current_origin="curated").promote_to is None


def test_review_ignores_runs_of_other_methods_and_proposes_from_divergence() -> None:
    runs = [_run(i, executed=("a", "c")) for i in range(6)] + [_run(i + 10) for i in range(6)]
    other = MethodRun("PX", "MTH-2", "1.0.0", "failed", (), (), False)
    review = review_method("MTH-1", [*runs, other], current_origin="mined")
    assert review.stats.runs == 12
    assert [(p.kind, p.tool, p.occurrences) for p in review.proposals] == [("make_optional", "b", 6)]


# --- SQL helpers through a scripted cursor -----------------------------------------------------


class ScriptedCursor:
    """Records every statement and answers from a script keyed by a fragment of the SQL."""

    def __init__(
        self, answers: dict[str, list[tuple[Any, ...]]] | None = None, rowcounts: Sequence[int] = ()
    ) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self._answers = answers or {}
        self._rowcounts = list(rowcounts)
        self.rowcount = 0
        self._last: list[tuple[Any, ...]] = []

    def execute(self, query: str, params: tuple[Any, ...] = ()) -> ScriptedCursor:
        assert query.count("%s") == len(params), f"placeholders do not match parameters in: {query}"
        self.calls.append((query, params))
        self._last = next((rows for frag, rows in self._answers.items() if frag in query), [])
        is_insert = query.lstrip().upper().startswith("INSERT")
        self.rowcount = self._rowcounts.pop(0) if is_insert and self._rowcounts else (1 if is_insert else 0)
        return self

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._last


def _rows(plan: str = PLAN, acceptance: str | None = "passed") -> RuntimeRows:
    return RuntimeRows(
        outcomes=(OutcomeRow(plan, "completed", {"cv": 2.5}),),
        step_runs=(
            StepRunRow(
                plan,
                "t_01_x",
                1,
                "CAP-000001",
                {"a": 1},
                {"v": True},
                "2026-12-17T10:00:00+00:00",
                acceptance,
            ),
        ),
    )


def test_rows_of_unknown_plans_are_reported_and_not_written() -> None:
    cur = ScriptedCursor({"FROM csk_runtime.plans": []})
    report = record_runtime_rows(cur, _rows())  # type: ignore[arg-type]
    assert report.unknown_plans == (PLAN,)
    assert (report.outcomes_written, report.step_runs_written) == (0, 0)
    assert not any(q.lstrip().startswith("INSERT") for q, _ in cur.calls)


def test_known_plans_are_written_and_a_repeated_outcome_is_counted_not_overwritten() -> None:
    cur = ScriptedCursor(
        {"FROM csk_runtime.plans": [(PLAN,)]}, rowcounts=[1, 0]
    )  # step inserted, outcome existed
    report = record_runtime_rows(cur, _rows())  # type: ignore[arg-type]
    assert (report.step_runs_written, report.outcomes_written, report.already_reported) == (1, 0, 1)
    assert all("ON CONFLICT" in q for q, _ in cur.calls if q.lstrip().startswith("INSERT"))
    assert not any(q.lstrip().startswith(("UPDATE", "DELETE")) for q, _ in cur.calls)


def test_an_acceptance_value_outside_the_vocabulary_is_refused_before_the_database() -> None:
    cur = ScriptedCursor({"FROM csk_runtime.plans": [(PLAN,)]})
    with pytest.raises(ValueError, match="acceptance_result"):
        record_runtime_rows(cur, _rows(acceptance="great"))  # type: ignore[arg-type]
    assert not any(q.lstrip().startswith("INSERT") for q, _ in cur.calls)


def test_fetching_runs_decides_verification_from_the_step_verdicts() -> None:
    plans = [
        (PLAN, "MTH-1", "1.0.0", "completed", [{"tool_names": ["a"]}, {"tool_names": ["b"]}]),
        (str(uuid.UUID(int=2)), "MTH-1", "1.0.0", "completed", [{"tool_names": ["a"]}]),
        (str(uuid.UUID(int=3)), "MTH-1", "1.0.0", "completed", [{"tool_names": ["a"]}]),
        (str(uuid.UUID(int=4)), "MTH-1", "1.0.0", "failed", []),
    ]
    steps = [
        (PLAN, "a", "passed", 1000.0),
        (PLAN, "b", "not_applicable", 500.0),
        (str(uuid.UUID(int=2)), "a", "failed", None),  # a failed verdict: not verified
        (str(uuid.UUID(int=3)), "a", None, None),  # never reported acceptance: not verified
    ]
    cur = ScriptedCursor({"FROM csk_runtime.plans": plans, "FROM csk_runtime.step_runs": steps})
    runs = fetch_method_runs(cur, "MTH-1", method_version="1.0.0")  # type: ignore[arg-type]
    assert [r.verified for r in runs] == [True, False, False, False]
    assert runs[0].planned_tools == ("a", "b") and runs[0].executed_tools == ("a", "b")
    assert runs[0].duration_ms == 1500.0
    assert runs[3].executed_tools == ()


def test_no_runs_means_no_second_query() -> None:
    cur = ScriptedCursor({"FROM csk_runtime.plans": []})
    assert fetch_method_runs(cur, "MTH-1") == []  # type: ignore[arg-type]
    assert len(cur.calls) == 1


def test_proposals_are_stored_once_per_finding_and_run_count() -> None:
    runs = [_run(i, executed=("a", "c")) for i in range(6)]
    cur = ScriptedCursor(
        {
            "FROM csk_runtime.plans": [
                (r.plan_id, "MTH-1", "1.0.0", "completed", [{"tool_names": [t]} for t in "abc"]) for r in runs
            ],
            "FROM csk_runtime.step_runs": [(r.plan_id, t, "passed", 1.0) for r in runs for t in "ac"],
        },
        rowcounts=[1],
    )
    review = review_stored_method(cur, "MTH-1", method_version="1.0.0", current_origin="curated")  # type: ignore[arg-type]
    inserts = [(q, p) for q, p in cur.calls if "revision_proposals" in q]
    assert len(review.proposals) == 1 and len(inserts) == 1
    assert "ON CONFLICT DO NOTHING" in inserts[0][0]
    assert inserts[0][1] == ("MTH-1", "1.0.0", "make_optional", "b", 6, 6)


# --- PostgreSQL (skipped without a database) ---------------------------------------------------


def _published_database(conn: psycopg.Connection[object]) -> tuple[uuid.UUID, uuid.UUID]:
    reset_database_schemas(conn)
    applied = apply_migrations(conn)
    assert "008_runtime_experience.sql" in applied
    publish_release(conn, deepcopy(build_valid_production_bundle()))
    user_id, session_id = uuid.uuid4(), uuid.uuid4()
    with conn.transaction():
        conn.execute(
            "INSERT INTO csk_gov.users (user_id, subject, display_name, role) VALUES (%s, %s, %s, %s)",
            (user_id, "agent-k5", "Agent K5", "agent"),
        )
        conn.execute("INSERT INTO csk_gov.clients (client_id, description) VALUES (%s, %s)", ("cli-k5", "K5"))
    ctx = ExposureContext(channel="production", allowed_visibilities=("public",))
    with conn.transaction(), conn.cursor() as cur:
        apply_db_security_context(cur, ctx)
        cur.execute(
            """
            INSERT INTO csk_runtime.sessions (
              session_id, user_id, client_id, app_id, app_version,
              capability_digest, release_id, autonomy_level
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (session_id, user_id, "cli-k5", "camera_calibration", "0.4.0", "d1", "rel-2026.12.13-prod", 2),
        )
    return user_id, session_id


def _insert_plan(
    cur: psycopg.Cursor[Any], session_id: uuid.UUID, plan_id: uuid.UUID, tool: str, n: int
) -> None:
    cur.execute(
        """
        INSERT INTO csk_runtime.plans
          (plan_id, session_id, method_id, method_version, release_id, plan, plan_hash, verdict)
        VALUES (%s, %s, 'MTH-000001', '1.0.0', 'rel-2026.12.13-prod', %s::jsonb, %s, 'valid')
        """,
        (plan_id, session_id, f'[{{"tool_names": ["{tool}"]}}]', f"hash-{n}"),
    )


def test_pg_outcomes_step_runs_and_review_round_trip(pg_conn: psycopg.Connection[object]) -> None:  # noqa: F811
    _, session_id = _published_database(pg_conn)
    tool = pg_conn.execute(
        "SELECT tool_name FROM csk_logic.capabilities WHERE entity_id = 'CAP-000001'"
    ).fetchone()
    assert tool is not None
    # 8 verified successes: with 7 the Wilson lower bound (0.646) is still under the 0.65 promotion bar.
    plan_ids = [uuid.uuid4() for _ in range(8)]
    with pg_conn.transaction(), pg_conn.cursor() as cur:
        for n, pid in enumerate(plan_ids):
            _insert_plan(cur, session_id, pid, str(tool[0]), n)
        rows = RuntimeRows(
            outcomes=tuple(OutcomeRow(str(p), "completed", {"cv": 2.0}) for p in plan_ids),
            step_runs=tuple(
                StepRunRow(str(p), "fuse", 1, "CAP-000001", {}, {}, "2026-12-17T10:00:00+00:00", "passed")
                for p in plan_ids
            ),
        )
        first = record_runtime_rows(cur, rows)
        again = record_runtime_rows(cur, rows)
        stray = record_runtime_rows(cur, RuntimeRows((OutcomeRow(str(uuid.uuid4()), "completed", {}),), ()))
    assert (first.outcomes_written, first.step_runs_written) == (8, 8)
    assert (again.outcomes_written, again.step_runs_written, again.already_reported) == (0, 0, 8)
    assert len(stray.unknown_plans) == 1

    with pg_conn.transaction(), pg_conn.cursor() as cur:
        review = review_stored_method(cur, "MTH-000001", method_version="1.0.0", current_origin="curated")
    assert review.stats.runs == 8 and review.verified_successes == 8
    assert review.promote_to == "agent_validated"


def test_pg_vocabularies_and_append_only_hold(pg_conn: psycopg.Connection[object]) -> None:  # noqa: F811
    _, session_id = _published_database(pg_conn)
    plan_id = uuid.uuid4()
    with pg_conn.transaction(), pg_conn.cursor() as cur:
        _insert_plan(cur, session_id, plan_id, "x", 0)
    with pytest.raises(psycopg.errors.CheckViolation), pg_conn.transaction():
        pg_conn.execute(
            "INSERT INTO csk_runtime.outcomes (plan_id, final_status) VALUES (%s, 'great')", (plan_id,)
        )
    with pytest.raises(psycopg.errors.CheckViolation), pg_conn.transaction():
        pg_conn.execute(
            """
            INSERT INTO csk_runtime.step_runs
              (plan_id, step_id, attempt, capability_id, started_at, acceptance_result)
            VALUES (%s, 's', 1, 'CAP-000001', now(), 'great')
            """,
            (plan_id,),
        )
    ctx = ExposureContext(channel="production", allowed_visibilities=("public",))
    with pg_conn.transaction(), pg_conn.cursor() as cur:
        apply_db_security_context(cur, ctx)
        cur.execute(
            """
            INSERT INTO csk_runtime.revision_proposals
              (method_id, method_version, kind, tool, runs, occurrences)
            VALUES ('MTH-000001', '1.0.0', 'make_optional', 'x', 6, 3)
            """
        )
    with pytest.raises(psycopg.errors.InsufficientPrivilege), pg_conn.transaction(), pg_conn.cursor() as cur:
        apply_db_security_context(cur, ctx)
        cur.execute("UPDATE csk_runtime.revision_proposals SET runs = 99")
