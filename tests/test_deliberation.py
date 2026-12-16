"""Decision points: diagnostics that activate on observed facts and gate an application action.

The tests deliberately use an invented domain: the engine must not know anything about the
phenomena it deliberates on.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.logic import StateVar, StateVocabulary, TruthValue, ValueType, evaluate_predicate
from metron_csk.logic.deliberation import (
    DecisionPoint,
    InvalidResolutionError,
    deliberate,
    validate_deliberation,
)
from metron_csk.store.exposure import ExposureContext

VOCAB = StateVocabulary(
    [
        StateVar("finding.probe_oven.crust", ValueType.STRING),
        StateVar("finding.weigh_dough.grams", ValueType.FLOAT),
    ]
)
BURNT = {"op": "eq", "var": "finding.probe_oven.crust", "value": "BURNT"}


def _spec(**changes: Any) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "before": ["serve"],
        "when": BURNT,
        "decider": "user",
        "question": "The crust is burnt. How should it be served?",
        "recommended": "scrape",
        "options": [
            {"id": "scrape", "label": "Scrape it", "actor": "agent", "arguments": {"finish": "scraped"}},
            {"id": "as_is", "label": "Serve as is", "actor": "agent"},
            {"id": "bake_again", "label": "Bake another one", "actor": "user"},
        ],
    }
    spec.update(changes)
    return spec


def _point(entity_id: str = "DIA-999001", **changes: Any) -> DecisionPoint:
    return DecisionPoint(entity_id=entity_id, label="Burnt crust", spec=_spec(**changes))


def _run(facts: dict[str, Any], *points: DecisionPoint, action: str = "serve", **kw: Any) -> Any:
    return deliberate(points or (_point(),), action=action, facts=facts, vocab=VOCAB, **kw)


def test_condition_holds_and_the_user_decides() -> None:
    out = _run({"finding.probe_oven.crust": "BURNT"})
    assert out["verdict"] == "ask"
    (decision,) = out["decisions"]
    assert decision["decision_id"] == "DIA-999001"
    assert decision["recommended"] == "scrape"
    assert decision["evidence"] == {"finding.probe_oven.crust": "BURNT"}
    assert [o["id"] for o in decision["options"]] == ["scrape", "as_is", "bake_again"]


def test_agent_level_decision_is_left_to_the_agent() -> None:
    out = _run({"finding.probe_oven.crust": "BURNT"}, _point(decider="agent"))
    assert out["verdict"] == "choose"


def test_condition_false_proceeds() -> None:
    assert _run({"finding.probe_oven.crust": "GOLDEN"})["verdict"] == "proceed"


def test_other_actions_are_not_gated() -> None:
    assert _run({"finding.probe_oven.crust": "BURNT"}, action="wash_up")["verdict"] == "proceed"


def test_unknown_asks_for_the_tool_that_produces_the_missing_fact() -> None:
    out = _run({})
    assert out["verdict"] == "observe"
    assert out["observe"] == ["probe_oven"]


def test_resolution_releases_the_action_with_the_option_arguments() -> None:
    out = _run({"finding.probe_oven.crust": "BURNT"}, resolutions={"DIA-999001": "scrape"})
    assert out["verdict"] == "proceed"
    assert out["arguments"] == {"finish": "scraped"}
    assert out["applied"] == [
        {
            "decision_id": "DIA-999001",
            "label": "Burnt crust",
            "option_id": "scrape",
            "option_label": "Scrape it",
            "decided_by": "answer",
        }
    ]


def test_a_delegable_decision_takes_the_recommended_option_when_autonomous() -> None:
    out = _run({"finding.probe_oven.crust": "BURNT"}, _point(delegable=True), autonomous=True)
    assert out["verdict"] == "proceed"
    assert out["arguments"] == {"finish": "scraped"}
    assert out["applied"][0]["decided_by"] == "delegation"


def test_a_delegable_decision_is_still_asked_without_autonomy() -> None:
    assert _run({"finding.probe_oven.crust": "BURNT"}, _point(delegable=True))["verdict"] == "ask"


def test_a_decision_is_not_delegable_unless_the_knowledge_says_so() -> None:
    assert _run({"finding.probe_oven.crust": "BURNT"}, autonomous=True)["verdict"] == "ask"


def test_an_explicit_answer_beats_delegation() -> None:
    out = _run(
        {"finding.probe_oven.crust": "BURNT"},
        _point(delegable=True),
        autonomous=True,
        resolutions={"DIA-999001": "as_is"},
    )
    assert out["arguments"] == {}
    assert out["applied"][0]["decided_by"] == "answer"


def test_autonomy_does_not_override_an_evaluation_error() -> None:
    out = _run({"finding.probe_oven.crust": 7}, _point(delegable=True), autonomous=True)
    assert out["verdict"] == "error"


def test_an_option_only_the_user_can_carry_out_stops_the_action() -> None:
    out = _run({"finding.probe_oven.crust": "BURNT"}, resolutions={"DIA-999001": "bake_again"})
    assert out["verdict"] == "stop"


def test_unknown_option_is_rejected() -> None:
    with pytest.raises(InvalidResolutionError):
        _run({"finding.probe_oven.crust": "BURNT"}, resolutions={"DIA-999001": "flambe"})


def test_evaluation_error_never_proceeds() -> None:
    assert _run({"finding.probe_oven.crust": 7})["verdict"] == "error"


def test_conflicting_answers_never_proceed() -> None:
    other = _point(
        "DIA-999002",
        options=[{"id": "glaze", "label": "Glaze", "actor": "agent", "arguments": {"finish": "glazed"}}],
        recommended="glaze",
    )
    out = _run(
        {"finding.probe_oven.crust": "BURNT"},
        _point(),
        other,
        resolutions={"DIA-999001": "scrape", "DIA-999002": "glaze"},
    )
    assert out["verdict"] == "error"


@given(value=st.one_of(st.none(), st.text(max_size=8), st.just("BURNT")))
def test_never_proceeds_unresolved_unless_the_condition_is_false(value: str | None) -> None:
    facts = {} if value is None else {"finding.probe_oven.crust": value}
    truth = evaluate_predicate(BURNT, facts, VOCAB).truth
    assert (_run(facts)["verdict"] == "proceed") == (truth is TruthValue.FALSE)


def test_result_does_not_depend_on_the_order_of_the_knowledge() -> None:
    a, b = _point(), _point("DIA-999002", decider="agent")
    facts = {"finding.probe_oven.crust": "BURNT"}
    assert _run(facts, a, b) == _run(facts, b, a)


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"when": {"op": "eq", "var": "finding.nobody.knows", "value": 1}}, "unknown"),
        ({"recommended": "flambe"}, "recommended"),
        ({"options": []}, "options"),
        ({"before": []}, "before"),
        ({"decider": "coin"}, "decider"),
        ({"delegable": "yes"}, "delegable"),
        ({"delegable": True, "recommended": None}, "delegable"),
        ({"delegable": True, "recommended": "bake_again"}, "delegable"),
    ],
)
def test_invalid_knowledge_is_reported(changes: dict[str, Any], code: str) -> None:
    issues = validate_deliberation(_spec(**changes), VOCAB)
    assert any(code in f"{i.path} {i.code}".lower() for i in issues), issues


def test_valid_knowledge_has_no_issues() -> None:
    assert validate_deliberation(_spec(), VOCAB) == []


# --- engine operation -----------------------------------------------------------------------------


def _engine(exposure: str = "full") -> tuple[MetronEngine, str]:
    def entity(eid: str, kind: str, body: dict[str, Any], exp: str = "full") -> dict[str, Any]:
        return {
            "entity_id": eid,
            "kind": kind,
            "slug": eid.lower(),
            "version": "1.0.0",
            "status": "reviewed",
            "visibility": "public",
            "exposure": exp,
            "app_ids": ["kitchen"],
            "product_modules": [],
            "label": "Burnt crust",
            "summary": "",
            "body": body,
        }

    bundle = {
        "release_id": "test",
        "entities": [
            entity(
                "VAR-999001",
                "variable",
                {"var_name": "finding.probe_oven.crust", "value_type": "string"},
            ),
            entity("DIA-999001", "diagnostic", {"deliberation": _spec()}, exposure),
            entity("DIA-999009", "diagnostic", {"symptoms": ["prose only"]}),
        ],
    }
    engine = MetronEngine(InMemoryBundleBackend(bundle))
    opened = engine.open_session(
        user_subject="t",
        user_id="t",
        client_id="t",
        role="admin",
        app_id="kitchen",
        app_version="1",
        capability_digest="",
        exposure_ctx=ExposureContext(
            channel="staging",
            allowed_visibilities=("public",),
            allowed_modules=(),
        ),
    )
    return engine, str(opened["session_id"])


def test_engine_records_observations_and_deliberates_on_them() -> None:
    engine, sid = _engine()
    out = engine.deliberate(
        sid, "serve", observations={"finding.probe_oven.crust": "BURNT", "finding.not.declared": 3}
    )
    assert out["verdict"] == "ask"
    assert out["recorded"] == 1
    # Facts persist in the session: the next call needs no observations.
    out = engine.deliberate(sid, "serve", resolutions={"DIA-999001": "as_is"})
    assert out["verdict"] == "proceed"


def test_engine_hides_evidence_of_eval_only_knowledge() -> None:
    engine, sid = _engine(exposure="eval_only")
    out = engine.deliberate(sid, "serve", observations={"finding.probe_oven.crust": "BURNT"})
    assert out["verdict"] == "ask"
    assert out["decisions"][0]["evidence"] == {}


def test_engine_ignores_knowledge_of_another_application() -> None:
    engine, sid = _engine()
    rec = engine.backend.get_session(sid)
    rec.app_id = "garage"
    out = engine.deliberate(sid, "serve", observations={"finding.probe_oven.crust": "BURNT"})
    assert out["verdict"] == "proceed"


def test_a_release_with_a_broken_decision_point_is_not_publishable() -> None:
    from pathlib import Path

    from metron_csk.store.validator import validate_release_bundle

    root = Path(__file__).resolve().parents[1]
    bundle = json.loads(
        (root / "knowledge/releases/m9_multiapp_bundle.json").read_text(encoding="utf-8")
    )
    target = next(e for e in bundle["entities"] if e["kind"] == "diagnostic")
    baseline = {(i.path, i.code) for i in validate_release_bundle(bundle)}
    target["body"]["deliberation"] = _spec(
        when={"op": "eq", "var": "finding.nobody.knows", "value": "x"}
    )
    new = [i for i in validate_release_bundle(bundle) if (i.path, i.code) not in baseline]
    assert [i for i in new if ".body.deliberation.when" in i.path], new


def test_prototype_server_accepts_the_login_the_desktop_app_sends() -> None:
    """The app posts only username and password; the client id is assigned by the server."""
    import secrets
    import sys
    from pathlib import Path

    from fastapi.testclient import TestClient

    from metron_csk.api.http_app import create_http_app

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    try:
        from run_deliberation_prototype import build_auth
    finally:
        sys.path.pop(0)

    password = secrets.token_urlsafe(8)
    engine, _ = _engine()
    client = TestClient(create_http_app(engine, build_auth("someone", password)))
    response = client.post("/v1/auth/login", json={"username": "someone", "password": password})
    assert response.status_code == 200, response.text


# --- points that cannot be evaluated yet ----------------------------------------------------------


def test_pending_decisions_are_returned_together_with_observe() -> None:
    """A client that cannot produce the missing fact still has to put these to the user."""
    needs_weight = _point(
        "DIA-999000", when={"op": "gt", "var": "finding.weigh_dough.grams", "value": 900}
    )
    out = _run({"finding.probe_oven.crust": "BURNT"}, _point(), needs_weight)
    assert out["verdict"] == "observe"
    assert out["observe"] == ["weigh_dough"]
    assert [d["decision_id"] for d in out["decisions"]] == ["DIA-999001"]


# --- alerts: conditions on lists of messages (ADR 0009) -------------------------------------------

ALERTS = "finding.session.warnings"
ALERT_VOCAB = StateVocabulary(
    [StateVar(ALERTS, ValueType.LIST), StateVar("finding.probe_oven.crust", ValueType.STRING)]
)
SMOKE = {"op": "contains", "var": ALERTS, "value": "smoke"}


@pytest.mark.parametrize(
    ("facts", "expected"),
    [
        ({}, TruthValue.UNKNOWN),
        ({ALERTS: None}, TruthValue.UNKNOWN),
        ({ALERTS: []}, TruthValue.FALSE),
        ({ALERTS: ["door left open"]}, TruthValue.FALSE),
        ({ALERTS: ["smoke"]}, TruthValue.TRUE),
        ({ALERTS: ["door left open", "SMOKE_DETECTED in oven 2"]}, TruthValue.TRUE),
        ({ALERTS: "smoke"}, TruthValue.ERROR),
        ({ALERTS: ["smoke", 7]}, TruthValue.ERROR),
        ({ALERTS: [7]}, TruthValue.ERROR),
    ],
)
def test_contains_truth_table(facts: dict[str, Any], expected: TruthValue) -> None:
    assert evaluate_predicate(SMOKE, facts, ALERT_VOCAB).truth is expected


@given(
    items=st.lists(st.text(max_size=12), max_size=6),
    needle=st.text(min_size=1, max_size=4).filter(lambda s: bool(s.strip())),
)
def test_contains_is_a_case_insensitive_search_over_the_messages(items: list[str], needle: str) -> None:
    node = {"op": "contains", "var": ALERTS, "value": needle}
    expected = any(needle.casefold() in item.casefold() for item in items)
    truth = evaluate_predicate(node, {ALERTS: items}, ALERT_VOCAB).truth
    assert truth is (TruthValue.TRUE if expected else TruthValue.FALSE)


@pytest.mark.parametrize(
    ("node", "code"),
    [
        ({"op": "contains", "var": ALERTS, "value": ""}, "invalid_literal"),
        ({"op": "contains", "var": ALERTS, "value": "   "}, "invalid_literal"),
        ({"op": "contains", "var": ALERTS, "value": 3}, "invalid_literal"),
        ({"op": "contains", "var": ALERTS}, "missing_field"),
        ({"op": "contains", "var": "finding.probe_oven.crust", "value": "x"}, "incompatible_var_type"),
    ],
)
def test_invalid_contains_is_reported(node: dict[str, Any], code: str) -> None:
    issues = validate_deliberation(_spec(when=node), ALERT_VOCAB)
    assert any(code in f"{i.code} {i.message}".lower() for i in issues), issues


def test_contains_is_in_the_published_predicate_schema() -> None:
    from pathlib import Path

    import jsonschema

    root = Path(__file__).resolve().parents[1]
    schema = json.loads((root / "schemas/predicate.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(SMOKE, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**SMOKE, "value": 3}, schema)


def test_an_alert_activates_a_decision_point() -> None:
    point = _point(when=SMOKE)

    def run(alerts: list[str]) -> str:
        out = deliberate((point,), action="serve", facts={ALERTS: alerts}, vocab=ALERT_VOCAB)
        return str(out["verdict"])

    assert run(["Smoke detected"]) == "ask"
    assert run(["door left open"]) == "proceed"


def test_the_application_vocabulary_declares_session_alerts_and_statuses() -> None:
    """What the camera-calibration checkpoint reports about its session must not be dropped."""
    from pathlib import Path

    import yaml

    root = Path(__file__).resolve().parents[1]
    doc = yaml.safe_load(
        (root / "knowledge/vocabularies/camera_calibration.findings.yaml").read_text(encoding="utf-8")
    )
    declared = {v["var_name"]: v["value_type"] for v in doc["variables"]}
    assert declared["finding.session.warnings"] == "list"
    stages = (
        "raw_target multicapture cgats_sample uniformity radio_color "
        "models analysis tone_curve profiles experiments"
    )
    for stage in stages.split():
        assert declared[f"finding.session.statuses.{stage}"] == "string"
