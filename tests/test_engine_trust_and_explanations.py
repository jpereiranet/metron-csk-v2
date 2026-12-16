"""Regression tests for ADR 0007: attested compliance facts, step validation and outcome-aware texts."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from metron_csk.api.auth import AuthManager
from metron_csk.api.http_app import create_http_app
from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.store.exposure import ExposureContext

ROOT = Path(__file__).resolve().parents[1]

GOOD = {
    "exposure_homogeneity_max_rel_err": 0.0,
    "illuminant_declared": True,
    "observer_declared": True,
    "xyz_scale_declared": True,
    "delta_e00_p95": 0.5,
    "uniformity_delta_l_max": 0.1,
}


@pytest.fixture
def engine() -> MetronEngine:
    return MetronEngine(
        InMemoryBundleBackend.from_json_files(
            ROOT / "knowledge/releases/m9_multiapp_bundle.json",
            ROOT / "knowledge/vocabularies/camera_calibration.state_vars.yaml",
        )
    )


@pytest.fixture
def sid(engine: MetronEngine) -> str:
    res = engine.open_session(
        user_subject="u",
        user_id="00000000-0000-0000-0000-000000000001",
        client_id="c",
        role="admin",
        app_id="camera_calibration",
        app_version="0.1.0",
        capability_digest="",
        exposure_ctx=ExposureContext(
            allowed_visibilities=("public", "licensed"),
            allowed_modules=(
                "core_science",
                "pro_calibration",
                "heritage_compliance_kaas",
                "profile_forensics_kaas",
            ),
        ),
    )
    return str(res["session_id"])


def _attest(engine: MetronEngine, sid: str, facts: dict[str, Any]) -> None:
    engine.observe(sid, facts, evidence_ref="run:test", attested=True)


# --- 1. compliance PASS needs facts attested by the application


def test_typed_metrics_cannot_pass_compliance(engine: MetronEngine, sid: str) -> None:
    res = engine.evaluate(sid, standard_id="STD-000001", metrics=GOOD)
    assert res["verdict"] == "INCONCLUSIVE"
    assert set(res["unattested_vars"]) == set(GOOD)
    assert all(e["outcome"] == "blocked" for e in res["evaluations"])
    assert not any("pass" in str(e["action"]) for e in res["evaluations"])


def test_claiming_app_state_as_source_is_not_attestation(engine: MetronEngine, sid: str) -> None:
    engine.observe(sid, GOOD, source="app_state", evidence_ref="trust-me")
    assert engine.evaluate(sid, standard_id="STD-000001")["verdict"] == "INCONCLUSIVE"


def test_attested_facts_can_pass_compliance(engine: MetronEngine, sid: str) -> None:
    _attest(engine, sid, GOOD)
    res = engine.evaluate(sid, standard_id="STD-000001")
    assert res["verdict"] == "PASS"
    assert res["unattested_vars"] == []


def test_a_metric_argument_overrides_and_voids_attestation(engine: MetronEngine, sid: str) -> None:
    _attest(engine, sid, GOOD)
    res = engine.evaluate(sid, standard_id="STD-000001", metrics={"delta_e00_p95": 0.1})
    assert res["verdict"] == "INCONCLUSIVE"
    assert res["unattested_vars"] == ["delta_e00_p95"]


def test_a_later_unattested_observation_voids_attestation(engine: MetronEngine, sid: str) -> None:
    _attest(engine, sid, GOOD)
    engine.observe(sid, {"delta_e00_p95": 0.1}, source="agent")
    assert engine.evaluate(sid, standard_id="STD-000001")["verdict"] == "INCONCLUSIVE"


def test_bad_typed_metrics_still_fail(engine: MetronEngine, sid: str) -> None:
    res = engine.evaluate(sid, standard_id="STD-000001", metrics={**GOOD, "delta_e00_p95": 9.0})
    assert res["verdict"] == "FAIL"


def test_attestation_requires_an_evidence_reference(engine: MetronEngine, sid: str) -> None:
    with pytest.raises(ValueError, match="evidence_ref"):
        engine.observe(sid, GOOD, attested=True)


def test_a_typed_compliance_verdict_is_not_reported(engine: MetronEngine, sid: str) -> None:
    engine.observe(sid, {"compliance_verdict": "PASS"}, source="agent")
    sections = {s["key"]: s["metrics"] for s in engine.report(sid)["sections"]}
    assert sections["compliance"]["compliance_verdict"] is None


def test_attestation_comes_from_the_http_header_not_the_payload(engine: MetronEngine) -> None:
    mgr = AuthManager(secret_key="k")
    mgr.register_local_account(
        user_subject="u",
        password="pw",
        role="admin",
        client_id="c",
        allowed_modules=("core_science", "pro_calibration", "heritage_compliance_kaas"),
    )
    client = TestClient(create_http_app(engine, mgr, rate_limiter=MagicMock()))
    token = client.post("/v1/auth/login", json={"username": "u", "password": "pw", "client_id": "c"})
    auth = {"Authorization": f"Bearer {token.json()['access_token']}"}

    def call(tool: str, body: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
        r = client.post(f"/v1/tools/{tool}", json=body, headers={**auth, **(headers or {})})
        assert r.status_code == 200, r.text
        return r.json()

    s = call("csk_open_session", {"app_id": "camera_calibration", "app_version": "0.1.0"})["session_id"]
    body = {"session_id": s, "observations": GOOD, "evidence_ref": "run:1"}
    call("csk_observe", {**body, "attested": True, "source": "app_attested"})
    assert call("csk_evaluate", {"session_id": s, "standard_id": "STD-000001"})["verdict"] == "INCONCLUSIVE"
    call("csk_observe", body, {"X-Metron-Fact-Origin": "app"})
    assert call("csk_evaluate", {"session_id": s, "standard_id": "STD-000001"})["verdict"] == "PASS"


# --- 2. csk_validate_plan validates the steps it receives


def test_out_of_order_steps_are_invalid(engine: MetronEngine, sid: str) -> None:
    res = engine.validate_plan(
        sid, method_id="MTH-000001", steps=[{"step_id": "s05_sample"}, {"step_id": "s01_load"}]
    )
    assert res["verdict"] == "invalid"
    assert res["blocked_at"] == "s05_sample"


def test_steps_resolve_by_tool_name(engine: MetronEngine, sid: str) -> None:
    res = engine.validate_plan(
        sid, method_id="MTH-000001", steps=[{"tool_names": ["export_stage_09_profile"]}]
    )
    assert res["verdict"] == "invalid"
    assert res["blocked_at"] is not None
    assert res["unresolved_steps"] == []


@pytest.mark.parametrize(
    "step",
    [
        {"step_id": "made_up"},
        {"tool_names": ["format_hard_drive"]},
        {"step_id": "s01_load", "tool_names": ["export_stage_09_profile"]},
        {},
    ],
)
def test_unresolvable_steps_are_invalid(engine: MetronEngine, sid: str, step: dict[str, Any]) -> None:
    res = engine.validate_plan(sid, method_id="MTH-000001", steps=[step])
    assert res["verdict"] == "invalid"
    assert len(res["unresolved_steps"]) == 1


def test_an_empty_step_list_is_invalid(engine: MetronEngine, sid: str) -> None:
    assert engine.validate_plan(sid, method_id="MTH-000001", steps=[])["verdict"] == "invalid"


def test_without_steps_the_stored_method_is_simulated(engine: MetronEngine, sid: str) -> None:
    res = engine.validate_plan(sid, method_id="MTH-000001")
    assert res["simulation_completed"] is True
    assert res["step_count"] == 11


def test_a_valid_prefix_is_simulated_as_given(engine: MetronEngine, sid: str) -> None:
    res = engine.validate_plan(
        sid, method_id="MTH-000001", steps=[{"step_id": "s01_load"}, {"step_id": "s02_detect"}]
    )
    assert res["simulation_completed"] is True
    assert res["step_count"] == 2


# --- 3. rule texts match the outcome


def _text(engine: MetronEngine, sid: str, lang: str) -> str:
    res = engine.evaluate(sid, rule_ids=["RUL-000001"], lang=lang)
    return str(res["evaluations"][0]["user_text"])


def test_text_when_the_rule_is_satisfied(engine: MetronEngine, sid: str) -> None:
    engine.observe(sid, {"saturated": False})
    es = _text(engine, sid, "es")
    assert "se cumple" in es and "saturated=False" in es
    assert "se detectó" not in es
    en = _text(engine, sid, "en")
    assert "satisfied" in en and "was detected" not in en


def test_text_when_the_rule_is_violated(engine: MetronEngine, sid: str) -> None:
    engine.observe(sid, {"saturated": True})
    assert "se detectó saturación" in _text(engine, sid, "es")


def test_text_when_the_fact_is_missing(engine: MetronEngine, sid: str) -> None:
    es = _text(engine, sid, "es")
    assert "no se puede evaluar" in es and "saturated" in es
    assert "se detectó" not in es


@pytest.mark.parametrize(("value", "triggered"), [(5000.0, True), (10.0, False)])
def test_applicability_rules_use_their_message_only_when_triggered(
    engine: MetronEngine, sid: str, value: float, triggered: bool
) -> None:
    engine.observe(sid, {"gram_condition_number": value})
    text = engine.evaluate(sid, rule_ids=["RUL-000002"], lang="en")["evaluations"][0]["text"]
    assert ("is ill-conditioned" in text) is triggered
    assert ("not triggered" in text) is (not triggered)


def test_explain_uses_the_same_outcome_aware_text(engine: MetronEngine, sid: str) -> None:
    engine.observe(sid, {"saturated": False})
    res = engine.explain(sid, rule_id="RUL-000001", lang="es")
    assert "se cumple" in res["user_text"] and "se detectó" not in res["user_text"]
