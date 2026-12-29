"""Decision points travel inside a release and are served from PostgreSQL (ADR 0008)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import psycopg
import yaml

from metron_csk.deliberation_knowledge import add_deliberation_knowledge
from metron_csk.engine import MetronEngine, PostgresBackend
from metron_csk.store import ExposureContext, apply_migrations, publish_release
from metron_csk.store.validator import validate_release_bundle
from tests.test_store_postgres import pg_conn  # noqa: F401  (ephemeral database fixture)

ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE = ROOT / "knowledge"
STATUS = "finding.run_stage_05_uniformity.uniformity.virtual_flatfield.diagnosis.status"


REQUEST = "finding.request.prepare_stage_05_06_dataset."


def _bundle() -> dict[str, Any]:
    path = KNOWLEDGE / "releases" / "m9_multiapp_bundle.json"
    bundle: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return bundle


def test_every_authored_decision_point_is_in_the_release_and_validates() -> None:
    bundle = _bundle()
    summary = add_deliberation_knowledge(bundle, KNOWLEDGE)
    # A file without a ``deliberation`` block is knowledge only: it stops nobody.
    authored = {
        p.stem
        for p in (KNOWLEDGE / "deliberation").glob("*.yaml")
        if "deliberation" in yaml.safe_load(p.read_text(encoding="utf-8"))
    }
    assert not authored & {"DIA-900001", "DIA-900012"}
    assert set(summary.decision_points) == authored
    served = {e["entity_id"] for e in bundle["entities"] if "deliberation" in e["body"]}
    assert served == authored
    assert validate_release_bundle(bundle, schemas_dir=ROOT / "schemas") == []


def test_extending_a_diagnostic_keeps_its_content_and_creates_a_new_version() -> None:
    original = next(e for e in _bundle()["entities"] if e["entity_id"] == "DIA-000003")
    bundle = _bundle()
    add_deliberation_knowledge(bundle, KNOWLEDGE)
    extended = [e for e in bundle["entities"] if e["entity_id"] == "DIA-000003"]
    assert len(extended) == 1
    assert extended[0]["version"] != original["version"]
    for key, value in original["body"].items():
        assert extended[0]["body"][key] == value


def test_adding_the_knowledge_twice_is_idempotent() -> None:
    once, twice = _bundle(), _bundle()
    add_deliberation_knowledge(once, KNOWLEDGE)
    add_deliberation_knowledge(twice, KNOWLEDGE)
    add_deliberation_knowledge(twice, KNOWLEDGE)
    assert once == twice


def test_published_to_postgres_and_served_by_the_engine(pg_conn: psycopg.Connection[Any]) -> None:  # noqa: F811
    apply_migrations(pg_conn)
    bundle = _bundle()
    bundle["channel"] = "staging"
    bundle["release_id"] = "test-deliberation"
    add_deliberation_knowledge(bundle, KNOWLEDGE)
    publish_release(pg_conn, bundle, schemas_dir=ROOT / "schemas")
    pg_conn.execute(
        "INSERT INTO csk_gov.users (user_id, subject, display_name, role) "
        "VALUES ('00000000-0000-0000-0000-000000000001', 'test', 'Test', 'agent')"
    )
    pg_conn.execute(
        "INSERT INTO csk_gov.clients (client_id, description) VALUES ('camera_calibration-mcp', 'Test')"
    )

    info = pg_conn.info
    dsn = psycopg.conninfo.make_conninfo(info.dsn, password=info.password)
    vocab_path = KNOWLEDGE / "vocabularies" / "camera_calibration.state_vars.yaml"
    backend = PostgresBackend(dsn, vocab_path, channel="staging")
    try:
        # finding.* variables are not in the YAML: they can only come from the release.
        assert STATUS in backend.vocabulary
        engine = MetronEngine(backend)
        opened = engine.open_session(
            user_subject="test",
            user_id="00000000-0000-0000-0000-000000000001",
            client_id="camera_calibration-mcp",
            role="agent",
            app_id="camera_calibration",
            app_version="test",
            capability_digest="",
            exposure_ctx=ExposureContext(
                channel="staging",
                allowed_visibilities=("public", "licensed"),
                allowed_modules=("core_science", "pro_calibration", "profile_forensics_kaas"),
            ),
        )
        sid = str(opened["session_id"])
        action = "prepare_stage_05_06_dataset"

        vff = STATUS.removesuffix("diagnosis.status")
        observed = {
            STATUS: "LIKELY_NONUNIFORMITY",
            vff + "diagnosis.correction_recommended": True,
            vff + "scene_linear": True,
            REQUEST + "nonuniformity_status": "LIKELY_NONUNIFORMITY",
            REQUEST + "nonuniformity_correction_recommended": True,
            REQUEST + "veil_status": "NO_EVIDENCE",
        }
        asked = engine.deliberate(sid, action, observations=observed)
        assert asked["verdict"] == "ask"
        assert [d["decision_id"] for d in asked["decisions"]] == ["DIA-000003"]

        answered = engine.deliberate(sid, action, resolutions={"DIA-000003": "compensate"})
        assert answered["verdict"] == "proceed"
        assert answered["arguments"] == {"virtual_flatfield_action": "compensate_patch_samples"}

        delegated = engine.deliberate(sid, action, autonomous=True)
        assert delegated["verdict"] == "ask"

        stopped = engine.deliberate(sid, action, resolutions={"DIA-000003": "retake"})
        assert stopped["verdict"] == "stop"
    finally:
        backend.close()
