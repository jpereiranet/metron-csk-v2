"""M8 tests: key rotation, rate limiting, access_log retention, bilingual suite, and engine properties."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from benchmarks.agent_suite import run_bilingual_agent_suite
from metron_csk.api import AuthManager, RateLimiter, create_http_app
from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.store.exposure import ExposureContext
from metron_csk.store.retention import partition_name_for_month

REPO_ROOT = Path(__file__).resolve().parents[1]
BUNDLE_PATH = REPO_ROOT / "knowledge" / "releases" / "m5_reference_case.json"
VOCAB_PATH = REPO_ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml"


def test_bilingual_agent_suite_passes_with_zero_false_pass() -> None:
    summary = run_bilingual_agent_suite()
    assert summary.tasks_passed == summary.total_tasks
    assert summary.false_pass_count == 0
    assert summary.max_calls_per_task <= 15
    assert summary.es_en_parity_score == 1.0


def test_key_rotation_and_rate_limiter() -> None:
    backend = InMemoryBundleBackend.from_json_files(BUNDLE_PATH, VOCAB_PATH)
    engine = MetronEngine(backend)
    auth = AuthManager(secret_key="key-v1")
    auth.register_local_account(
        user_subject="agent1",
        password="pw",
        role="agent",
        client_id="cli1",
    )
    limiter = RateLimiter(max_requests=2, window_seconds=60.0)
    app = create_http_app(engine, auth, rate_limiter=limiter)
    client = TestClient(app)

    token_v1 = client.post(
        "/v1/auth/login",
        json={"username": "agent1", "password": "pw", "client_id": "cli1"},
    ).json()["access_token"]

    # Rotate key: old token remains valid until retired
    auth.rotate_key("key-v2")
    assert client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token_v1}"}).status_code == 200

    token_v2 = client.post(
        "/v1/auth/login",
        json={"username": "agent1", "password": "pw", "client_id": "cli1"},
    ).json()["access_token"]
    assert client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token_v2}"}).status_code == 200

    # 4th call within window hits 429 Too Many Requests (3 already used above)
    r4 = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token_v2}"})
    assert r4.status_code == 429

    # After retiring old key, v1 token is rejected (401)
    auth.retire_old_keys()
    assert client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token_v1}"}).status_code == 401


def test_partition_naming_helper() -> None:
    assert partition_name_for_month(date(2026, 12, 13)) == "access_log_2026_12"
    assert partition_name_for_month(date(2027, 1, 5)) == "access_log_2027_01"


@given(
    de_p95=st.floats(min_value=0.0, max_value=15.0, allow_nan=False, allow_infinity=False),
    unif_dl=st.floats(min_value=0.0, max_value=15.0, allow_nan=False, allow_infinity=False),
    homog=st.floats(min_value=0.0, max_value=1e-3, allow_nan=False, allow_infinity=False),
    illum=st.booleans(),
    obs=st.booleans(),
)
@settings(max_examples=30, deadline=None)
def test_engine_decisions_reproducible_and_language_independent(
    de_p95: float,
    unif_dl: float,
    homog: float,
    illum: bool,
    obs: bool,
) -> None:
    backend = InMemoryBundleBackend.from_json_files(BUNDLE_PATH, VOCAB_PATH)
    engine = MetronEngine(backend)
    ctx = ExposureContext(
        channel="production",
        allowed_visibilities=("public", "licensed"),
        allowed_modules=("core_science", "pro_calibration", "heritage_compliance_kaas"),
    )
    s = engine.open_session(
        user_subject="prop_agent",
        user_id="00000000-0000-0000-0000-000000000002",
        client_id="prop_client",
        role="agent",
        app_id="camera_calibration",
        app_version="0.1.0",
        capability_digest=backend.capability_digest,
        exposure_ctx=ctx,
    )
    sid = s["session_id"]
    metrics = {
        "delta_e00_p95": de_p95,
        "uniformity_delta_l_max": unif_dl,
        "exposure_homogeneity_max_rel_err": homog,
        "illuminant_declared": illum,
        "observer_declared": obs,
        "xyz_scale_declared": True,
        "cv_delta_e00_mean": 1.0,
        "train_delta_e00_mean": 1.0,
    }
    res_en_1 = engine.evaluate(sid, standard_id="STD-000001", metrics=metrics, lang="en")
    res_en_2 = engine.evaluate(sid, standard_id="STD-000001", metrics=metrics, lang="en")
    res_es = engine.evaluate(sid, standard_id="STD-000001", metrics=metrics, lang="es")

    assert res_en_1["verdict"] == res_en_2["verdict"] == res_es["verdict"]
    assert res_en_1["release_id"] == res_es["release_id"]
    assert [e["action"] for e in res_en_1["evaluations"]] == [
        e["action"] for e in res_es["evaluations"]
    ]
