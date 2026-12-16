"""Production ASGI entrypoint for the Metron CSK v2 HTTP API server."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI

from metron_csk.api.auth import AuthManager
from metron_csk.api.http_app import create_http_app
from metron_csk.api.rate_limit import RateLimiter
from metron_csk.engine import InMemoryBundleBackend, KnowledgeBackend, MetronEngine, PostgresBackend


def _default_repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def token_ttl_from_env() -> int:
    """Bearer token lifetime in seconds, from ``METRON_CSK_TOKEN_TTL_SECONDS`` (default one hour)."""
    raw = os.environ.get("METRON_CSK_TOKEN_TTL_SECONDS", "").strip() or "3600"
    if not raw.isdecimal() or int(raw) <= 0:
        raise RuntimeError("METRON_CSK_TOKEN_TTL_SECONDS must be a positive number of seconds")
    return int(raw)


def create_app_from_env() -> FastAPI:
    """Build the FastAPI app from environment variables / ``.env``."""
    load_dotenv()
    root = _default_repo_root()
    dsn = os.environ.get("DATABASE_URL", "").strip()
    channel = os.environ.get("METRON_CSK_CHANNEL", "production").strip() or "production"
    vocab_path = Path(
        os.environ.get(
            "METRON_CSK_VOCAB_PATH",
            str(root / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml"),
        )
    )
    bundle_path = Path(
        os.environ.get(
            "METRON_CSK_BUNDLE_PATH",
            str(root / "knowledge" / "releases" / "m9_multiapp_bundle.json"),
        )
    )

    backend: KnowledgeBackend
    if dsn:
        backend = PostgresBackend(dsn, vocab_path, channel=channel)
    elif os.environ.get("METRON_CSK_ALLOW_INMEMORY", "0") == "1":
        backend = InMemoryBundleBackend.from_json_files(bundle_path, vocab_path)
    else:
        raise RuntimeError(
            "DATABASE_URL is required (or set METRON_CSK_ALLOW_INMEMORY=1 for local dev)"
        )

    raw_secrets = os.environ.get("METRON_CSK_AUTH_SECRETS", "").strip()
    secret_keys = [s.strip() for s in raw_secrets.split(",") if s.strip()] if raw_secrets else None
    auth_manager = AuthManager(
        secret_key=os.environ.get("METRON_CSK_AUTH_SECRET"),
        secret_keys=secret_keys,
        database_url=dsn or None,
        channel=channel,
        token_ttl_seconds=token_ttl_from_env(),
    )
    max_req = int(os.environ.get("METRON_CSK_RATE_LIMIT", "120"))
    limiter = RateLimiter(max_requests=max_req, window_seconds=60.0)
    engine = MetronEngine(backend)
    return create_http_app(engine, auth_manager, rate_limiter=limiter)
