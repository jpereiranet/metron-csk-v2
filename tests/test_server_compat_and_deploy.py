"""Tests for compatible /v1/* REST KaaS routes, ASGI entrypoint, and Coolify server/ package."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from metron_csk.api import AuthManager, create_http_app
from metron_csk.api.server import create_app_from_env
from metron_csk.engine import InMemoryBundleBackend, MetronEngine

REPO_ROOT = Path(__file__).resolve().parents[1]
BUNDLE_PATH = REPO_ROOT / "knowledge" / "releases" / "m9_multiapp_bundle.json"
VOCAB_PATH = REPO_ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml"


def test_compat_v1_rest_routes_for_desktop_clients() -> None:
    backend = InMemoryBundleBackend.from_json_files(BUNDLE_PATH)
    engine = MetronEngine(backend)
    auth = AuthManager(secret_key="compat-test-secret")
    auth.register_local_account(
        user_subject="desktop_user",
        password="pw",
        role="agent",
        client_id="desktop_app",
        allowed_visibilities=("public", "licensed"),
        allowed_modules=("core_science", "pro_calibration", "heritage_compliance_kaas", "imageqa_pro"),
    )
    client = TestClient(create_http_app(engine, auth))
    token = client.post(
        "/v1/auth/login",
        json={"username": "desktop_user", "password": "pw", "client_id": "desktop_app"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/health").status_code == 200
    assert client.get("/v1/search", params={"q": "ISO 19264"}, headers=headers).status_code == 200
    assert client.get("/v1/entities/GOL-000001", headers=headers).status_code == 200
    assert client.get("/v1/documents/GOL-000001/sections/main", headers=headers).status_code == 200
    assert (
        client.get(
            "/v1/ui-help",
            params={"app_id": "imageqa_evo", "panel_id": "chart", "control_id": "roi"},
            headers=headers,
        ).status_code
        == 200
    )
    rec = client.post(
        "/v1/protocols/recommend",
        json={"app_id": "camera_calibration", "conditions": {"query": "single capture RAW"}},
        headers=headers,
    )
    assert rec.status_code == 200
    assert rec.json()["matches"][0]["goal_id"] == "GOL-000001"

    val = client.post(
        "/v1/plans/validate",
        json={"method_id": "MTH-000001"},
        headers=headers,
    )
    assert val.status_code == 200
    # Ephemeral session has no facts: safety rules are unknown -> fail-closed (never "valid").
    assert val.json()["verdict"] == "inconclusive"

    audit = client.post(
        "/v1/compliance/audit",
        json={
            "standard_id": "STD-000001",
            "metrics": {
                "delta_e00_p95": 1.4,
                "uniformity_delta_l_max": 2.0,
                "exposure_homogeneity_max_rel_err": 1e-8,
                "cv_delta_e00_mean": 1.0,
                "train_delta_e00_mean": 1.0,
            },
            "metadata": {
                "illuminant_declared": True,
                "observer_declared": True,
                "xyz_scale_declared": True,
            },
        },
        headers=headers,
    )
    assert audit.status_code == 200
    # Metrics typed into the request are not compliance evidence (ADR 0007).
    assert audit.json()["verdict"] == "INCONCLUSIVE"
    assert "delta_e00_p95" in audit.json()["unattested_vars"]

    diag = client.post(
        "/v1/diagnostics/infer",
        json={"symptoms": ["overfitting", "polynomial"]},
        headers=headers,
    )
    assert diag.status_code == 200
    assert diag.json()["hypotheses"][0]["diagnostic_id"] == "DIA-000005"


def test_asgi_factory_and_coolify_server_directory(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("METRON_CSK_ALLOW_INMEMORY", "1")
    monkeypatch.setenv("METRON_CSK_AUTH_SECRET", "factory-test-secret")
    app = create_app_from_env()
    client = TestClient(app)
    r = client.get("/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    server_dir = REPO_ROOT / "server"
    assert (server_dir / "Dockerfile").is_file()
    assert (server_dir / "docker-compose.yml").is_file()
    assert (server_dir / "requirements.txt").is_file()
    assert (server_dir / ".env.example").is_file()
    assert (server_dir / "app_src" / "src" / "metron_csk" / "api" / "server.py").is_file()
    assert (
        server_dir / "app_src" / "knowledge" / "releases" / "m9_multiapp_bundle.json"
    ).is_file()
