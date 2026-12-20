"""PostgreSQL 17 integration tests: migrations, publisher, immutability, RLS, append-only (M2)."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from copy import deepcopy

import dotenv
import psycopg
import pytest
from psycopg import sql

from metron_csk.logic import StateVar, StateVocabulary, ValueType
from metron_csk.store import (
    ExposureContext,
    ImmutabilityError,
    ReleaseValidationError,
    apply_db_security_context,
    apply_migrations,
    evaluate_rule_from_db,
    publish_release,
    query_live_entities,
    reset_database_schemas,
)
from tests.test_store_validation import build_valid_production_bundle

EPHEMERAL_TEST_DB = "metron_csk_v2_pytest_tmp"


def _replace_dbname(dsn: str, dbname: str) -> str:
    info = psycopg.conninfo.conninfo_to_dict(dsn)
    info["dbname"] = dbname
    return psycopg.conninfo.make_conninfo(**info)


@pytest.fixture(scope="module")
def pg_conn() -> Iterator[psycopg.Connection[object]]:
    dotenv.load_dotenv(".env")
    test_url = os.environ.get("TEST_DATABASE_URL")
    if test_url:
        with psycopg.connect(test_url, autocommit=True, connect_timeout=5) as conn:
            reset_database_schemas(conn)
            yield conn
            reset_database_schemas(conn)
        return

    # The testing server first: these tests create and drop databases.
    base_url = os.environ.get("DATABASE_URL_TESTING") or os.environ.get("DATABASE_URL")
    if not base_url:
        pytest.skip("No testing or main database URL is configured")

    admin_url = _replace_dbname(base_url, "postgres")
    try:
        with psycopg.connect(admin_url, autocommit=True, connect_timeout=5) as admin_conn:
            admin_conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(EPHEMERAL_TEST_DB)
                )
            )
            admin_conn.execute(
                sql.SQL("CREATE DATABASE {}").format(sql.Identifier(EPHEMERAL_TEST_DB))
            )
    except psycopg.Error as exc:
        pytest.skip(f"PostgreSQL unavailable for integration tests: {exc}")

    test_dsn = _replace_dbname(base_url, EPHEMERAL_TEST_DB)
    try:
        with psycopg.connect(test_dsn, autocommit=True, connect_timeout=5) as conn:
            yield conn
    finally:
        with psycopg.connect(admin_url, autocommit=True, connect_timeout=5) as admin_conn:
            admin_conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(EPHEMERAL_TEST_DB)
                )
            )


def test_migrations_from_scratch_and_idempotency(pg_conn: psycopg.Connection[object]) -> None:
    reset_database_schemas(pg_conn)
    applied_1 = apply_migrations(pg_conn)
    assert applied_1 == [
        "001_extensions_and_roles.sql",
        "002_csk_core.sql",
        "003_csk_logic.sql",
        "004_csk_runtime_and_gov.sql",
        "005_rls_policies.sql",
        "006_access_log_retention.sql",
        "007_user_password_hash.sql",
        "008_runtime_experience.sql",
    ]
    applied_2 = apply_migrations(pg_conn)
    assert applied_2 == []


def test_atomic_publisher_immutability_rls_and_exposure(pg_conn: psycopg.Connection[object]) -> None:
    reset_database_schemas(pg_conn)
    apply_migrations(pg_conn)

    # 1. Invalid production bundle fails validation and leaves releases empty
    bad_bundle = deepcopy(build_valid_production_bundle())
    bad_bundle["entities"][5]["status"] = "draft"
    with pytest.raises(ReleaseValidationError):
        publish_release(pg_conn, bad_bundle)
    assert pg_conn.execute("SELECT count(*) FROM csk_core.releases").fetchone() == (0,)

    # 2. Publish staging release containing a draft entity
    staging_bundle = deepcopy(build_valid_production_bundle())
    staging_bundle["release_id"] = "rel-staging-1"
    staging_bundle["channel"] = "staging"
    staging_bundle["entities"].append(
        {
            "entity_id": "MET-000099",
            "kind": "metric",
            "slug": "met-draft-experimental",
            "version": "0.1.0",
            "canonical_lang": "en",
            "status": "draft",
            "visibility": "public",
            "exposure": "full",
            "app_ids": ["camera_calibration"],
            "product_modules": [],
            "domains": ["multicapture"],
            "label": "Experimental metric",
            "summary": "Unreviewed draft metric.",
            "body": {"unit": "ratio"},
            "review": {"verification_level": "pending_visual_check"},
            "ip_clearance": "proprietary",
        }
    )
    assert publish_release(pg_conn, staging_bundle) == "rel-staging-1"

    # Staging without include_drafts hides draft; staging with include_drafts shows it
    st_no_draft = query_live_entities(
        pg_conn,
        ExposureContext(channel="staging", allowed_visibilities=("public",), include_drafts=False),
    )
    assert all(r["entity_id"] != "MET-000099" for r in st_no_draft)

    st_with_draft = query_live_entities(
        pg_conn,
        ExposureContext(channel="staging", allowed_visibilities=("public",), include_drafts=True),
    )
    assert any(r["entity_id"] == "MET-000099" for r in st_with_draft)

    # 3. Publish valid production release
    prod_bundle = build_valid_production_bundle()
    assert publish_release(pg_conn, prod_bundle) == "rel-2026.12.13-prod"

    # Public-only caller sees public entities, NOT licensed VAR-000002 or RUL-000002
    public_rows = query_live_entities(
        pg_conn,
        ExposureContext(
            channel="production",
            allowed_visibilities=("public",),
            allowed_modules=(),
            include_drafts=True,  # Ignored in production by RLS & v_live!
        ),
    )
    public_ids = {r["entity_id"] for r in public_rows}
    assert "RUL-000001" in public_ids
    assert "RUL-000002" not in public_ids
    assert "CAP-000001" not in public_ids  # requires module 'multicapture_pol'
    assert "MET-000099" not in public_ids

    # Licensed caller with 'multicapture_pol' module sees RUL-000002 redacted as eval_only
    licensed_rows = query_live_entities(
        pg_conn,
        ExposureContext(
            channel="production",
            allowed_visibilities=("public", "licensed"),
            allowed_modules=("multicapture_pol",),
        ),
    )
    by_id = {r["entity_id"]: r for r in licensed_rows}
    assert "CAP-000001" in by_id
    assert by_id["RUL-000002"]["body"] == {"eval_only": True}
    assert "predicate" not in by_id["RUL-000002"]["body"]

    # Server-side evaluation of eval_only rule yields verdict without eval_tree
    vocab = StateVocabulary([StateVar("dolp_max", ValueType.FLOAT, min_value=0.0)])
    eval_res = evaluate_rule_from_db(
        pg_conn,
        ExposureContext(
            channel="production",
            allowed_visibilities=("public", "licensed"),
            allowed_modules=("multicapture_pol",),
        ),
        "RUL-000002",
        {"dolp_max": 1.25},
        vocab,
    )
    assert eval_res["truth"] == "false"
    assert eval_res["blocking"] is True
    assert "eval_tree" not in eval_res

    # 4. Translation staleness view reports stale = False for valid translations
    stale_flags = pg_conn.execute(
        "SELECT entity_id, field, stale FROM csk_core.v_translation_state ORDER BY entity_id, field"
    ).fetchall()
    assert stale_flags
    assert all(flag is False for _, _, flag in stale_flags)

    # 5. Immutability: SQL UPDATE on entity_versions fails; republishing modified version fails
    with pytest.raises(psycopg.errors.RaiseException), pg_conn.transaction():
        pg_conn.execute(
            "UPDATE csk_core.entity_versions SET summary = 'tampered' WHERE entity_id = 'RUL-000001'"
        )

    tampered = deepcopy(prod_bundle)
    tampered["release_id"] = "rel-prod-2"
    tampered["entities"][5]["summary"] = "Modified without bumping version"
    with pytest.raises(ImmutabilityError):
        publish_release(pg_conn, tampered)

    # 6. Append-only csk_runtime and csk_gov.access_log under csk_service role
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()
    with pg_conn.transaction():
        pg_conn.execute(
            "INSERT INTO csk_gov.users (user_id, subject, display_name, role) VALUES (%s, %s, %s, %s)",
            (user_id, "agent-1", "Agent One", "agent"),
        )
        pg_conn.execute(
            "INSERT INTO csk_gov.clients (client_id, description) VALUES (%s, %s)",
            ("cli-test", "Test client"),
        )

    ctx = ExposureContext(channel="production", allowed_visibilities=("public",))
    with pg_conn.transaction(), pg_conn.cursor() as cur:
        apply_db_security_context(cur, ctx)
        cur.execute(
            """
            INSERT INTO csk_runtime.sessions (
              session_id, user_id, client_id, app_id, app_version,
              capability_digest, release_id, autonomy_level
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (session_id, user_id, "cli-test", "camera_calibration", "0.4.0", "d1", "rel-2026.12.13-prod", 2),
        )
        cur.execute(
            "INSERT INTO csk_runtime.facts (session_id, var_name, value) VALUES (%s, %s, %s)",
            (session_id, "capture_count", "2"),
        )

    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        pg_conn.transaction(),
        pg_conn.cursor() as cur,
    ):
        apply_db_security_context(cur, ctx)
        cur.execute("UPDATE csk_runtime.facts SET value = '99' WHERE session_id = %s", (session_id,))

    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        pg_conn.transaction(),
        pg_conn.cursor() as cur,
    ):
        apply_db_security_context(cur, ctx)
        cur.execute("DELETE FROM csk_runtime.sessions WHERE session_id = %s", (session_id,))
