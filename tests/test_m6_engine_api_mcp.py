"""Tests for M6 engine, hybrid RRF retrieval, auth/exposure, HTTP API, and 16 MCP tools."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from metron_csk.api import AuthManager, create_http_app
from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.mcp import create_mcp_server

REPO_ROOT = Path(__file__).resolve().parents[1]
BUNDLE_PATH = REPO_ROOT / "knowledge" / "releases" / "m5_reference_case.json"
VOCAB_PATH = REPO_ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml"


def _build_stack() -> tuple[MetronEngine, AuthManager, InMemoryBundleBackend]:
    backend = InMemoryBundleBackend.from_json_files(BUNDLE_PATH, VOCAB_PATH)
    engine = MetronEngine(backend)
    auth = AuthManager(secret_key="test-secret-key-m6")
    auth.register_local_account(
        user_subject="lab_agent",
        password="secret",
        role="agent",
        client_id="cam_cal_desktop",
        allowed_visibilities=("public", "licensed"),
        allowed_modules=("core_science", "pro_calibration", "heritage_compliance_kaas"),
    )
    auth.register_local_account(
        user_subject="basic_user",
        password="secret",
        role="agent",
        client_id="basic_client",
        allowed_visibilities=("public", "licensed"),
        allowed_modules=("core_science",),
    )
    return engine, auth, backend


def test_http_api_requires_auth_and_runs_reference_workflow() -> None:
    engine, auth, backend = _build_stack()
    app = create_http_app(engine, auth)
    client = TestClient(app)

    assert client.get("/v1/health").status_code == 200
    assert client.get("/v1/auth/me").status_code == 401
    unauth = client.post(
        "/v1/tools/csk_open_session",
        json={"app_id": "camera_calibration", "app_version": "0.1.0"},
    )
    assert unauth.status_code == 401

    login = client.post(
        "/v1/auth/login",
        json={"username": "lab_agent", "password": "secret", "client_id": "cam_cal_desktop"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Open session
    r_open = client.post(
        "/v1/tools/csk_open_session",
        headers=headers,
        json={
            "app_id": "camera_calibration",
            "app_version": "0.1.0",
            "capability_digest": backend.capability_digest,
            "lang": "en",
        },
    )
    assert r_open.status_code == 200
    sid = r_open.json()["session_id"]
    assert r_open.json()["capability_digest_match"] is True

    # 2. Find procedure (hybrid RRF)
    r_find = client.post(
        "/v1/tools/csk_find_procedure",
        headers=headers,
        json={"session_id": sid, "query": "single capture RAW DCP"},
    )
    assert r_find.status_code == 200
    assert r_find.json()["matches"][0]["goal_id"] == "GOL-000001"

    # 3. Plan & validate
    r_plan = client.post(
        "/v1/tools/csk_plan",
        headers=headers,
        json={"session_id": sid, "target_id": "GOL-000001"},
    )
    assert r_plan.status_code == 200
    plan_id = r_plan.json()["plan_id"]
    assert r_plan.json()["simulation_completed"] is True

    r_val = client.post(
        "/v1/tools/csk_validate_plan",
        headers=headers,
        json={"session_id": sid, "plan_id": plan_id},
    )
    assert r_val.status_code == 200
    # No facts observed yet: safety rules are unknown, so the plan is inconclusive (fail-closed).
    assert r_val.json()["verdict"] == "inconclusive"

    # 4. Observe, check step, next actions
    client.post(
        "/v1/tools/csk_observe",
        # Recorded by the application, so it can support a compliance PASS (ADR 0007).
        headers={**headers, "X-Metron-Fact-Origin": "app"},
        json={
            "session_id": sid,
            "evidence_ref": "test:reference_workflow",
            "observations": {
                "raw_loaded": True,
                "workflow_mode": "RAW_TO_DCP",
                "target_detected": True,
                "target_geometry_confirmed": True,
                "reference_loaded": True,
                "illuminant_declared": True,
                "observer_declared": True,
                "xyz_scale_declared": True,
                "delta_e00_p95": 1.4,
                "uniformity_delta_l_max": 2.1,
                "exposure_homogeneity_max_rel_err": 1e-8,
                "saturated": False,
                "kish_effective_sample_size": 20.0,
                "jacobian_min_det": 1.0,
                "dolp_max": 0.5,
            },
        },
    )
    r_val2 = client.post(
        "/v1/tools/csk_validate_plan",
        headers=headers,
        json={"session_id": sid, "plan_id": plan_id},
    )
    assert r_val2.json()["verdict"] == "valid"

    r_next = client.post(
        "/v1/tools/csk_next_actions",
        headers=headers,
        json={"session_id": sid, "plan_id": plan_id},
    )
    assert r_next.status_code == 200
    assert r_next.json()["next_actions"][0]["step_id"] == "s05_sample"

    r_chk = client.post(
        "/v1/tools/csk_check_step",
        headers=headers,
        json={"session_id": sid, "step_id": "s05_sample", "plan_id": plan_id},
    )
    assert r_chk.status_code == 200
    assert r_chk.json()["allowed"] is True

    # 5. Evaluate ISO 19264-1 (eval_only: never leaks predicate)
    r_eval_en = client.post(
        "/v1/tools/csk_evaluate",
        headers=headers,
        json={"session_id": sid, "standard_id": "STD-000001", "lang": "en"},
    )
    assert r_eval_en.status_code == 200
    eval_en = r_eval_en.json()
    assert eval_en["verdict"] == "PASS"
    assert "eval_tree" not in eval_en["evaluations"][0]

    # Language independence: ES gives identical verdict & outcome
    r_eval_es = client.post(
        "/v1/tools/csk_evaluate",
        headers=headers,
        json={"session_id": sid, "standard_id": "STD-000001", "lang": "es"},
    )
    assert r_eval_es.json()["verdict"] == eval_en["verdict"]
    assert r_eval_es.json()["evaluations"][0]["action"] == eval_en["evaluations"][0]["action"]
    assert r_eval_es.json()["evaluations"][0]["user_text"] != eval_en["evaluations"][0]["user_text"]

    # 6. Diagnose, explain, report, close
    r_diag = client.post(
        "/v1/tools/csk_diagnose",
        headers=headers,
        json={"session_id": sid, "query": "overfitting polynomial"},
    )
    assert r_diag.json()["hypotheses"][0]["diagnostic_id"] == "DIA-000005"

    r_exp = client.post(
        "/v1/tools/csk_explain",
        headers=headers,
        json={"session_id": sid, "rule_id": "RUL-000009"},
    )
    assert r_exp.json()["grounding_claims"][0]["claim_id"] == "CLM-000009"

    r_rep = client.post(
        "/v1/tools/csk_report",
        headers=headers,
        json={"session_id": sid, "lang": "es"},
    )
    assert r_rep.status_code == 200
    assert "Resumen de Conformidad" in r_rep.json()["user_headings"]["title_compliance"]

    r_close = client.post(
        "/v1/tools/csk_close_session",
        headers=headers,
        json={"session_id": sid},
    )
    assert r_close.status_code == 200
    assert r_close.json()["closed"] is True
    assert len(backend.access_log) >= 11


def test_entitlement_blocks_unauthorized_standard_and_recovery_user_gate() -> None:
    engine, auth, _backend = _build_stack()
    app = create_http_app(engine, auth)
    client = TestClient(app)

    token = client.post(
        "/v1/auth/login",
        json={"username": "basic_user", "password": "secret", "client_id": "basic_client"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    sid = client.post(
        "/v1/tools/csk_open_session",
        headers=headers,
        json={"app_id": "camera_calibration", "app_version": "0.1.0"},
    ).json()["session_id"]

    # basic_client lacks heritage_compliance_kaas -> cannot get STD-000001
    r_std = client.post(
        "/v1/tools/csk_get",
        headers=headers,
        json={"session_id": sid, "entity_id": "STD-000001"},
    )
    assert r_std.status_code == 404

    # Manual ROI recovery workflow hits user_gate when target_detected is False
    plan_id = client.post(
        "/v1/tools/csk_plan",
        headers=headers,
        json={"session_id": sid, "target_id": "GOL-000002"},
    ).json()["plan_id"]
    client.post(
        "/v1/tools/csk_observe",
        headers=headers,
        json={"session_id": sid, "observations": {"raw_loaded": True, "target_detected": False}},
    )
    nxt = client.post(
        "/v1/tools/csk_next_actions",
        headers=headers,
        json={"session_id": sid, "plan_id": plan_id},
    ).json()
    assert nxt["next_actions"][0]["step_id"] == "r03_manual_roi_gate"
    assert nxt["next_actions"][0]["step_kind"] == "user_gate"


def test_mcp_server_registers_all_16_csk_tools() -> None:
    engine, auth, _backend = _build_stack()
    _, ident = auth.authenticate(
        user_subject="lab_agent", password="secret", client_id="cam_cal_desktop"
    )
    mcp = create_mcp_server(engine, lambda: ident)
    tools = asyncio.run(mcp.list_tools())
    names = {t.name for t in tools}
    expected = {
        "csk_open_session",
        "csk_observe",
        "csk_find_procedure",
        "csk_plan",
        "csk_next_actions",
        "csk_validate_plan",
        "csk_check_step",
        "csk_evaluate",
        "csk_interpret",
        "csk_diagnose",
        "csk_report",
        "csk_lookup",
        "csk_get",
        "csk_describe_vocabulary",
        "csk_explain",
        "csk_close_session",
        "csk_report_outcome",
    }
    assert expected <= names
    assert len(names) == 17


def test_check_step_and_validate_plan_fail_closed_on_unknown_safety_rule() -> None:
    """Regression (audit C3): unevaluable safety rules must never yield allowed/valid."""
    from metron_csk.logic import RuleScope

    engine, auth, backend = _build_stack()
    app = create_http_app(engine, auth)
    client = TestClient(app)
    token = client.post(
        "/v1/auth/login",
        json={"username": "lab_agent", "password": "secret", "client_id": "cam_cal_desktop"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    sid = client.post(
        "/v1/tools/csk_open_session",
        headers=headers,
        json={"app_id": "camera_calibration", "app_version": "0.1.0"},
    ).json()["session_id"]
    plan_id = client.post(
        "/v1/tools/csk_plan", headers=headers, json={"session_id": sid, "target_id": "GOL-000001"}
    ).json()["plan_id"]

    # No facts observed: every safety rule is unknown (on_unknown=block/ask).
    rules = [
        e
        for e in backend.list_entities(
            backend._sessions[sid].exposure_ctx, kind="rule", include_unredacted_internal=True
        )
        if e["body"]["scope"] in (RuleScope.SAFETY.value, "precondition")
    ]
    assert rules, "reference bundle must contain safety rules"

    chk = client.post(
        "/v1/tools/csk_check_step",
        headers=headers,
        json={"session_id": sid, "step_id": "s01_load", "plan_id": plan_id},
    ).json()
    assert chk["allowed"] is False
    assert chk["blocking_rules"]

    val = client.post(
        "/v1/tools/csk_validate_plan", headers=headers, json={"session_id": sid, "plan_id": plan_id}
    ).json()
    assert val["verdict"] != "valid"
