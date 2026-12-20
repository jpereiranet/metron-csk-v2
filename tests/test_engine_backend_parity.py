"""Engine parity tests: the same agent scenario must behave identically on both backends.

Audit C2: ``PostgresBackend`` (the production path) previously had no tests. These run the M6/M8
reference scenario against ``InMemoryBundleBackend`` and ``PostgresBackend`` (ephemeral PG 17 DB).
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import dotenv
import psycopg
import pytest
from psycopg import sql

from benchmarks.goal_suite import load_bundle, run_goal_suite
from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.engine import InMemoryBundleBackend, MetronEngine, PostgresBackend
from metron_csk.engine.store_backend import KnowledgeBackend
from metron_csk.store import apply_migrations, publish_release
from metron_csk.store.exposure import ExposureContext

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_PATH = ROOT / "knowledge" / "releases" / "m5_reference_case.json"
VOCAB_PATH = ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml"
EPHEMERAL_DB = "metron_csk_v2_pytest_engine"
USER_ID = "00000000-0000-0000-0000-000000000001"
CLIENT_ID = "ci_client"

CTX = ExposureContext(
    channel="production",
    allowed_visibilities=("public", "licensed"),
    allowed_modules=("core_science", "pro_calibration", "heritage_compliance_kaas"),
)


def _with_db(dsn: str, dbname: str) -> str:
    info = psycopg.conninfo.conninfo_to_dict(dsn)
    info["dbname"] = dbname
    return psycopg.conninfo.make_conninfo(**info)


@pytest.fixture(scope="module")
def pg_dsn() -> Iterator[str]:
    dotenv.load_dotenv(".env")
    # The testing server first: these tests create and drop databases.
    base = os.environ.get("DATABASE_URL_TESTING") or os.environ.get("DATABASE_URL")
    if not base:
        pytest.skip("Neither DATABASE_URL_TESTING nor DATABASE_URL is configured")
    admin = _with_db(base, "postgres")
    try:
        with psycopg.connect(admin, autocommit=True, connect_timeout=5) as conn:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(EPHEMERAL_DB))
            )
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(EPHEMERAL_DB)))
    except psycopg.Error as exc:
        pytest.skip(f"PostgreSQL unavailable: {exc}")
    dsn = _with_db(base, EPHEMERAL_DB)
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            apply_migrations(conn)
            bundle = json.loads(BUNDLE_PATH.read_text(encoding="utf-8"))
            publish_release(conn, bundle)
            conn.execute(
                "INSERT INTO csk_gov.users (user_id, subject, display_name, role) "
                "VALUES (%s, 'ci_agent', 'CI agent', 'agent')",
                (USER_ID,),
            )
            conn.execute(
                "INSERT INTO csk_gov.clients (client_id, description) VALUES (%s, 'CI client')",
                (CLIENT_ID,),
            )
        yield dsn
    finally:
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(EPHEMERAL_DB))
            )


@pytest.fixture(params=["memory", "postgres"])
def engine(request: pytest.FixtureRequest) -> MetronEngine:
    backend: KnowledgeBackend
    if request.param == "memory":
        backend = InMemoryBundleBackend.from_json_files(BUNDLE_PATH, VOCAB_PATH)
    else:
        dsn = request.getfixturevalue("pg_dsn")
        backend = PostgresBackend(dsn, VOCAB_PATH, channel="production")
    return MetronEngine(backend)


def _open(engine: MetronEngine, lang: str = "en") -> str:
    res = engine.open_session(
        user_subject="ci_agent",
        user_id=USER_ID,
        client_id=CLIENT_ID,
        role="agent",
        app_id="camera_calibration",
        app_version="0.1.0",
        capability_digest=engine.backend.capability_digest,
        exposure_ctx=CTX,
        lang=lang,
    )
    return str(res["session_id"])


def test_release_metadata_matches_bundle(engine: MetronEngine) -> None:
    bundle: dict[str, Any] = json.loads(BUNDLE_PATH.read_text(encoding="utf-8"))
    assert engine.backend.release_id == bundle["release_id"]
    assert engine.backend.capability_digest == bundle["capability_digest"]


@pytest.mark.parametrize(
    ("query", "lang", "goal"),
    [
        ("single capture RAW DCP", "en", "GOL-000001"),
        ("perfil RAW a DCP en monocaptura", "es", "GOL-000001"),
        ("manual ROI recovery", "en", "GOL-000002"),
        ("recuperar geometria ROI manual", "es", "GOL-000002"),
        ("esquinas", "es", "GOL-000002"),  # token exists only in the Spanish translation
        # Spanish-only vocabulary: must be found through derived translations, not English tokens.
        ("confirmación manual de esquinas cuando falla la detección", "es", "GOL-000002"),
    ],
)
def test_find_procedure_bilingual_parity(
    engine: MetronEngine, query: str, lang: str, goal: str
) -> None:
    sid = _open(engine, lang)
    res = engine.find_procedure(sid, query, lang=lang)
    assert res["matches"], "no match"
    assert res["matches"][0]["goal_id"] == goal


def test_reference_workflow_fail_closed(engine: MetronEngine) -> None:
    sid = _open(engine)
    plan = engine.plan(sid, "GOL-000001")
    assert plan["simulation_completed"] is True
    plan_id = plan["plan_id"]
    # Capability ids must resolve to the application tool names the agent will call.
    assert all(not t.startswith("CAP-") for st in plan["steps"] for t in st["tool_names"])

    # No facts: safety rules unknown -> never "valid" / never allowed.
    assert engine.validate_plan(sid, plan_id=plan_id)["verdict"] == "inconclusive"
    assert engine.check_step(sid, "s01_load", plan_id=plan_id)["allowed"] is False

    engine.observe(
        sid,
        {
            "raw_loaded": True,
            "workflow_mode": "RAW_TO_DCP",
            "saturated": False,
            "kish_effective_sample_size": 20.0,
            "jacobian_min_det": 1.0,
            "dolp_max": 0.5,
        },
    )
    assert engine.validate_plan(sid, plan_id=plan_id)["verdict"] == "valid"
    assert engine.check_step(sid, "s02_detect", plan_id=plan_id)["allowed"] is True
    nxt = engine.next_actions(sid, plan_id=plan_id)
    assert nxt["next_actions"][0]["step_id"] == "s02_detect"


def test_compliance_evaluation_and_explain(engine: MetronEngine) -> None:
    sid = _open(engine, "es")
    missing = engine.evaluate(sid, standard_id="STD-000001", metrics={})
    assert missing["verdict"] == "INCONCLUSIVE"
    expl = engine.explain(sid, rule_id="RUL-000001")
    assert any(c["claim_id"] == "CLM-000001" for c in expl["grounding_claims"])
    engine.close_session(sid)


def test_postgres_runtime_rows_are_written(pg_dsn: str) -> None:
    backend = PostgresBackend(pg_dsn, VOCAB_PATH, channel="production")
    eng = MetronEngine(backend)
    sid = _open(eng)
    plan = eng.plan(sid, "GOL-000001")
    eng.observe(sid, {"raw_loaded": True})
    eng.check_step(sid, "s02_detect", plan_id=plan["plan_id"])
    with psycopg.connect(pg_dsn) as conn:
        assert conn.execute(
            "SELECT count(*) FROM csk_runtime.sessions WHERE session_id = %s", (sid,)
        ).fetchone() == (1,)
        assert conn.execute(
            "SELECT count(*) FROM csk_runtime.plans WHERE session_id = %s", (sid,)
        ).fetchone() == (1,)
        n_facts = conn.execute(
            "SELECT count(*) FROM csk_runtime.facts WHERE session_id = %s", (sid,)
        ).fetchone()
        assert n_facts == (1,)
        n_log = conn.execute(
            "SELECT count(*) FROM csk_gov.access_log WHERE session_id = %s", (sid,)
        ).fetchone()
        assert n_log is not None and n_log[0] >= 4


def test_vocab_loader_returns_vocabulary() -> None:
    vocab, _ = load_vocabulary_yaml(VOCAB_PATH)
    assert "saturated" in vocab


def test_distilled_k4_bundle_publishes_to_staging_and_stays_out_of_production(pg_dsn: str) -> None:
    """Audit C4: distilled docs/chunks/claims publish on the staging channel only."""
    from metron_csk.distill.ingest import ClaimIdRegistry, build_k4_bundle

    staging_root = ROOT / "staging" / "distill_v2"
    if not (staging_root / "SRC-000003").exists():
        pytest.skip("distilled staging output not available")
    base = json.loads(BUNDLE_PATH.read_text(encoding="utf-8"))
    bundle, rep = build_k4_bundle(
        base,
        staging_root,
        ClaimIdRegistry.load(ROOT / "knowledge" / "registries" / "claim_ids.json"),
        release_id="2026.12.15-k4-test",
        source_ids=["SRC-000003", "SRC-000006"],
        claim_policy="all",
    )
    assert rep.documents == 2 and rep.claims > 0
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        publish_release(conn, bundle)
        n_claims = conn.execute(
            "SELECT count(*) FROM csk_core.claims WHERE claim_id >= 'CLM-010001'"
        ).fetchone()
        assert n_claims == (rep.claims,)
        assert conn.execute("SELECT count(*) FROM csk_core.chunks").fetchone() == (rep.chunks,)
        hit = conn.execute(
            "SELECT count(*) FROM csk_core.chunks WHERE fts @@ plainto_tsquery('english', 'colour')"
        ).fetchone()
        assert hit is not None and hit[0] >= 1
        chans = dict(conn.execute("SELECT channel, release_id FROM csk_core.channel_pointers").fetchall())
        assert chans["production"] == "2026.12.13-m5-reference"
        assert chans["staging"] == "2026.12.15-k4-test"


def test_literature_passages_are_served_on_staging_and_hidden_from_production(pg_dsn: str) -> None:
    """Auto-approved documents are searchable and readable on staging only, on both backends."""
    base = json.loads(BUNDLE_PATH.read_text(encoding="utf-8"))
    bundle = {
        **base,
        "release_id": "2026.12.16-passages-test",
        "channel": "staging",
        "documents": [
            *base.get("documents", []),
            {
                "document_id": "DOC-SRC-999999",
                "version": "0.2.0",
                "layer": "L4",
                "doc_type": "literature_distillation",
                "canonical_lang": "en",
                "status": "reviewed",
                "visibility": "licensed",
                "product_modules": ["core_science"],
                "source_id": "SRC-999999",
                "verification_level": "pending_visual_check",
                "frontmatter": {
                    "approval": {"mode": "auto_dev"},
                    "upstream_origin": {"citation": "Test et al. (2026)"},
                },
            }
        ],
        "chunks": [
            *base.get("chunks", []),
            {
                "chunk_id": "CHK-SRC-999999-problem_and_scope-en",
                "document_id": "DOC-SRC-999999",
                "doc_version": "0.2.0",
                "anchor_id": "problem_and_scope",
                "language": "en",
                "heading": "Problem and scope",
                "ordinal": 1,
                "content": "Veiling glare limits the dynamic range of a camera.",
            }
        ],
    }
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        publish_release(conn, bundle)
    staging = ExposureContext(
        channel="staging", allowed_visibilities=CTX.allowed_visibilities, allowed_modules=CTX.allowed_modules
    )
    pg = PostgresBackend(pg_dsn, VOCAB_PATH, channel="staging")
    try:
        for backend in (pg, InMemoryBundleBackend(bundle)):
            hits = backend.search_passages(staging, "veiling glare")
            assert [h["document_id"] for h in hits] == ["DOC-SRC-999999"]
            assert hits[0]["citation"] == "Test et al. (2026)"
            doc = backend.get_document(staging, "DOC-SRC-999999")
            assert doc is not None and doc["sections"][0]["anchor_id"] == "problem_and_scope"
            assert backend.search_passages(CTX, "veiling glare") == []
            assert backend.get_document(CTX, "DOC-SRC-999999") is None
    finally:
        pg.close()


def test_postgres_agent_report_is_written_as_experience(pg_dsn: str) -> None:
    """ADR 0016: the outcome an agent reports reaches ``csk_runtime`` under the service role."""
    eng = MetronEngine(PostgresBackend(pg_dsn, VOCAB_PATH, channel="production"))
    sid = _open(eng)
    plan = eng.plan(sid, "GOL-000001")
    first = plan["steps"][0]
    run = {"step_id": first["step_id"], "tool_name": first["tool_names"][0], "acceptance_result": "passed"}

    eng.report_outcome(sid, "completed", steps=[run], quality={"mean_de00": 1.5})

    with psycopg.connect(pg_dsn) as conn:
        assert conn.execute(
            "SELECT final_status, quality FROM csk_runtime.outcomes WHERE plan_id = %s", (plan["plan_id"],)
        ).fetchone() == ("completed", {"mean_de00": 1.5})
        assert conn.execute(
            "SELECT step_id, attempt, acceptance_result FROM csk_runtime.step_runs WHERE plan_id = %s",
            (plan["plan_id"],),
        ).fetchall() == [(first["step_id"], 1, "passed")]


def test_the_goal_g0_behaves_the_same_from_postgresql(pg_dsn: str) -> None:
    """The whole goal suite against a published release, with the executions read back from SQL."""
    bundle = load_bundle()
    bundle["release_id"] = f"{bundle['release_id']}-g0"
    bundle["channel"] = "staging"  # as studio publishes it: G0 has no Spanish text yet
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        publish_release(conn, bundle)

    def recorded() -> list[str]:
        with psycopg.connect(pg_dsn, autocommit=True) as conn:
            return [str(r[0]) for r in conn.execute("SELECT final_status FROM csk_runtime.outcomes")]

    backend = PostgresBackend(pg_dsn, VOCAB_PATH, channel="staging")
    summary = run_goal_suite(target=(backend, recorded), channel="staging")
    assert {r.name: r.problems for r in summary.results if r.problems} == {}
    assert summary.false_export_count == 0

