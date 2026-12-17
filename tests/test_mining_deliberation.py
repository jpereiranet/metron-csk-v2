"""MP1: deliberation records in trace events (ADR 0012)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from metron_csk.logic import StateVar, StateVocabulary, ValueType
from metron_csk.logic.deliberation import DecisionPoint, deliberate
from metron_csk.mining import ingest_trace_events, parse_deliberations

VOCAB = StateVocabulary([StateVar("finding.probe_oven.crust", ValueType.STRING)])
POINT = DecisionPoint(
    entity_id="DIA-999001",
    label="Burnt crust",
    spec={
        "before": ["serve"],
        "when": {"op": "eq", "var": "finding.probe_oven.crust", "value": "BURNT"},
        "decider": "agent",
        "question": "The crust is burnt.",
        "recommended": "scrape",
        "options": [
            {"id": "scrape", "label": "Scrape it", "actor": "agent"},
            {"id": "as_is", "label": "Serve as is", "actor": "agent"},
        ],
    },
)


def _record(**changes: Any) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "decision_id": "DIA-999001",
        "decider": "agent",
        "options_offered": ["scrape", "as_is"],
        "recommended": "scrape",
        "chosen_option": "as_is",
        "decided_by": "answer",
        "facts": {"finding.probe_oven.crust": "BURNT"},
    }
    rec.update(changes)
    return rec


def test_a_record_exposes_the_alternatives_that_were_not_taken() -> None:
    (rec,), issues = parse_deliberations([_record()])
    assert issues == []
    assert rec.resolved
    assert rec.alternatives_not_taken == ("scrape",)
    assert rec.followed_recommendation is False


def test_following_the_recommendation_is_recorded_as_such() -> None:
    (rec,), _ = parse_deliberations([_record(chosen_option="scrape", decided_by="delegation")])
    assert rec.followed_recommendation is True


def test_an_unresolved_decision_is_kept_as_abandoned_not_as_a_choice() -> None:
    (rec,), issues = parse_deliberations([_record(chosen_option=None, decided_by=None)])
    assert issues == []
    assert not rec.resolved
    assert rec.followed_recommendation is None
    assert rec.alternatives_not_taken == ("scrape", "as_is")


@pytest.mark.parametrize(
    ("changes", "fragment"),
    [
        ({"chosen_option": "burn_it"}, "not among the options offered"),
        ({"recommended": "bake_again"}, "'recommended'"),
        ({"decided_by": "oracle"}, "'decided_by'"),
        ({"chosen_option": None, "decided_by": "answer"}, "no option was chosen"),
        ({"options_offered": []}, "at least one option"),
        ({"options_offered": ["scrape", "scrape"]}, "duplicate"),
        ({"decider": "committee"}, "'decider'"),
        ({"facts": ["x"]}, "'facts'"),
    ],
)
def test_malformed_records_are_reported_and_never_repaired(changes: dict[str, Any], fragment: str) -> None:
    records, issues = parse_deliberations([_record(**changes)])
    assert records == []
    assert any(fragment in m for m in issues), issues


def test_one_bad_record_does_not_discard_the_valid_ones() -> None:
    records, issues = parse_deliberations([_record(), _record(chosen_option="nope"), "junk"])
    assert len(records) == 1
    assert len(issues) == 2


def test_absent_deliberations_are_not_an_error() -> None:
    assert parse_deliberations(None) == ([], [])


def test_ingestion_attaches_records_and_issues_to_the_step() -> None:
    event = {
        "sequence": 1,
        "session_id": "S1",
        "event_type": "operation.completed",
        "operation_id": "camera_calibration.mcp.serve",
        "extensions": {"csk_m7": {"deliberations": [_record(), _record(chosen_option="nope")]}},
    }
    (step,) = ingest_trace_events([event])
    assert [r.decision_id for r in step.deliberations] == ["DIA-999001"]
    assert len(step.deliberation_issues) == 1


def test_events_without_deliberation_are_unchanged() -> None:
    (step,) = ingest_trace_events([{"sequence": 1, "event_type": "operation.completed"}])
    assert step.deliberations == ()
    assert step.deliberation_issues == ()


def test_the_engine_result_contains_everything_a_trace_record_needs() -> None:
    """The ``applied`` entry of ``deliberate`` must round-trip into a valid trace record."""
    out = deliberate(
        (POINT,),
        action="serve",
        facts={"finding.probe_oven.crust": "BURNT"},
        vocab=VOCAB,
        resolutions={"DIA-999001": "as_is"},
    )
    (applied,) = out["applied"]
    raw = {
        "decision_id": applied["decision_id"],
        "decider": applied["decider"],
        "options_offered": applied["options_offered"],
        "recommended": applied["recommended"],
        "chosen_option": applied["option_id"],
        "decided_by": applied["decided_by"],
        "facts": applied["evidence"],
    }
    (rec,), issues = parse_deliberations([raw])
    assert issues == []
    assert rec.chosen_option == "as_is"
    assert rec.followed_recommendation is False


# --- JSON Schema stays in step with the reader -------------------------------------------------

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas" / "trace-deliberation.schema.json"


def _schema_errors(raw: dict[str, Any]) -> int:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return len(list(Draft202012Validator(schema).iter_errors(raw)))


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"chosen_option": "scrape", "decided_by": "delegation"},
        {"chosen_option": None, "decided_by": None},
    ],
)
def test_schema_and_reader_accept_the_same_valid_records(changes: dict[str, Any]) -> None:
    raw = _record(**changes)
    assert _schema_errors(raw) == 0
    assert parse_deliberations([raw])[1] == []


@pytest.mark.parametrize(
    "changes",
    [
        {"decided_by": "oracle"},
        {"chosen_option": None, "decided_by": "answer"},
        {"chosen_option": "scrape", "decided_by": None},
        {"decider": "committee"},
        {"options_offered": []},
        {"options_offered": ["scrape", "scrape"]},
    ],
)
def test_schema_and_reader_reject_the_same_invalid_records(changes: dict[str, Any]) -> None:
    raw = _record(**changes)
    assert _schema_errors(raw) > 0
    assert parse_deliberations([raw])[0] == []
