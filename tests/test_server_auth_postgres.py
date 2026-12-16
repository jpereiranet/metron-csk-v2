"""Regression tests for database-backed login (the password must actually be verified)."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from metron_csk.api import auth as auth_mod
from metron_csk.api.auth import AuthenticationError, AuthManager, hash_password


def _manager(monkeypatch: pytest.MonkeyPatch, stored_hash: str | None) -> AuthManager:
    cur = MagicMock()
    cur.__enter__.return_value = cur

    def execute(sql: str, params: Any) -> Any:
        res = MagicMock()
        if "csk_gov.users" in sql:
            res.fetchone.return_value = ("00000000-0000-0000-0000-000000000001", "agent", True, stored_hash)
        elif "csk_gov.clients" in sql:
            res.fetchone.return_value = (["public"], True)
        else:
            res.fetchall.return_value = [("core_science",)]
        return res

    cur.execute.side_effect = execute
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value = cur
    monkeypatch.setattr(auth_mod.psycopg, "connect", lambda _dsn: conn)
    return AuthManager(secret_key="k", database_url="postgresql://unused")


def test_wrong_password_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    mgr = _manager(monkeypatch, hash_password("right"))
    with pytest.raises(AuthenticationError):
        mgr.authenticate(user_subject="u", password="wrong", client_id="c")


def test_user_without_password_cannot_log_in(monkeypatch: pytest.MonkeyPatch) -> None:
    mgr = _manager(monkeypatch, None)
    with pytest.raises(AuthenticationError):
        mgr.authenticate(user_subject="u", password="anything", client_id="c")


def test_right_password_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    mgr = _manager(monkeypatch, hash_password("right"))
    _, ident = mgr.authenticate(user_subject="u", password="right", client_id="c")
    assert ident.user_subject == "u"


def test_hashes_are_salted() -> None:
    assert hash_password("same") != hash_password("same")


def test_deployment_channel_overrides_the_client_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    _manager(monkeypatch, hash_password("right"))
    mgr = AuthManager(secret_key="k", database_url="postgresql://unused", channel="production")
    token, ident = mgr.authenticate(user_subject="u", password="right", client_id="c", channel="staging")
    assert ident.channel == "production"
    assert mgr.verify_token(token).channel == "production"


def test_a_session_cannot_be_used_by_another_user() -> None:
    from pathlib import Path

    from fastapi.testclient import TestClient

    from metron_csk.api.http_app import create_http_app
    from metron_csk.engine import InMemoryBundleBackend, MetronEngine

    root = Path(__file__).resolve().parents[1]
    backend = InMemoryBundleBackend.from_json_files(
        root / "knowledge/releases/m9_multiapp_bundle.json",
        root / "knowledge/vocabularies/camera_calibration.state_vars.yaml",
    )
    mgr = AuthManager(secret_key="k")
    for name in ("alice", "mallory"):
        mgr.register_local_account(user_subject=name, password="pw", role="agent", client_id="cli")
    client = TestClient(create_http_app(MetronEngine(backend), mgr))

    def headers(name: str) -> dict[str, str]:
        r = client.post("/v1/auth/login", json={"username": name, "password": "pw", "client_id": "cli"})
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    opened = client.post(
        "/v1/tools/csk_open_session",
        json={"app_id": "camera_calibration", "app_version": "1"},
        headers=headers("alice"),
    ).json()
    body = {"session_id": opened["session_id"]}
    assert (
        client.post("/v1/tools/csk_describe_vocabulary", json=body, headers=headers("mallory")).status_code
        == 404
    )
    assert (
        client.post("/v1/tools/csk_describe_vocabulary", json=body, headers=headers("alice")).status_code
        == 200
    )


def test_login_without_client_id_uses_the_deployment_default() -> None:
    """camera-calibrations posts only ``username`` and ``password``."""
    from fastapi.testclient import TestClient

    from metron_csk.api.http_app import create_http_app

    mgr = AuthManager(secret_key="k")
    mgr.register_local_account(
        user_subject="desk", password="pw", role="agent", client_id="camera_calibration-mcp"
    )
    client = TestClient(create_http_app(MagicMock(), mgr))
    r = client.post("/v1/auth/login", json={"username": "desk", "password": "pw"})
    assert r.status_code == 200
    assert r.json()["client_id"] == "camera_calibration-mcp"


def test_login_reports_when_the_token_expires() -> None:
    """Without ``expires_in`` clients assume the token never expires and fail with 401 later."""
    from fastapi.testclient import TestClient

    from metron_csk.api.http_app import create_http_app

    mgr = AuthManager(secret_key="k", token_ttl_seconds=43200)
    mgr.register_local_account(user_subject="desk", password="pw", role="agent", client_id="cli")
    client = TestClient(create_http_app(MagicMock(), mgr))
    r = client.post("/v1/auth/login", json={"username": "desk", "password": "pw", "client_id": "cli"})
    assert r.status_code == 200
    assert r.json()["expires_in"] == 43200


@pytest.mark.parametrize(("raw", "expected"), [(None, 3600), ("", 3600), ("43200", 43200)])
def test_token_ttl_comes_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, raw: str | None, expected: int
) -> None:
    from metron_csk.api.server import token_ttl_from_env

    if raw is None:
        monkeypatch.delenv("METRON_CSK_TOKEN_TTL_SECONDS", raising=False)
    else:
        monkeypatch.setenv("METRON_CSK_TOKEN_TTL_SECONDS", raw)
    assert token_ttl_from_env() == expected


@pytest.mark.parametrize("raw", ["0", "-5", "12h"])
def test_invalid_token_ttl_is_rejected(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    from metron_csk.api.server import token_ttl_from_env

    monkeypatch.setenv("METRON_CSK_TOKEN_TTL_SECONDS", raw)
    with pytest.raises(RuntimeError):
        token_ttl_from_env()
