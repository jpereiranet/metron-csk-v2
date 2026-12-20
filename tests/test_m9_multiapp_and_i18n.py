"""Tests for M9 multi-app onboarding (imageqa_evo + scientific_raw), glossary, and L2/L3 migration."""

from __future__ import annotations

from pathlib import Path

import pytest

from metron_csk.catalog_knowledge import build_multiapp_bundle
from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.i18n.glossary import default_m9_glossary
from metron_csk.logic.method_simulation import simulate_method_entity
from metron_csk.store.exposure import ExposureContext
from metron_csk.store.validator import validate_release_bundle
from scripts.import_v1_l2_l3_pending import DEFAULT_V1_ROOT, migrate_v1_pending_to_canonical_en


def test_m9_multiapp_bundle_validates_and_retires_canonical_es() -> None:
    bundle, vocab = build_multiapp_bundle()
    issues = validate_release_bundle(bundle)
    assert issues == []
    assert all(e["canonical_lang"] == "en" for e in bundle["entities"])

    methods = {e["entity_id"]: e for e in bundle["entities"] if e["kind"] == "method"}
    assert {"MTH-000001", "MTH-000002", "MTH-100001", "MTH-200001"} <= set(methods)

    sim_iq = simulate_method_entity(methods["MTH-100001"], {}, vocab)
    assert sim_iq.completed is True
    assert sim_iq.final_facts["imageqa.report_generated"] is True

    sim_sr = simulate_method_entity(methods["MTH-200001"], {}, vocab)
    assert sim_sr.completed is True
    assert sim_sr.final_facts["raw.linear_export_completed"] is True


def test_unchanged_engine_serves_imageqa_evo_and_scientific_raw() -> None:
    bundle, vocab = build_multiapp_bundle()
    backend = InMemoryBundleBackend(bundle, vocab=vocab)
    engine = MetronEngine(backend)
    ctx = ExposureContext(
        channel="production",
        allowed_visibilities=("public", "licensed"),
        allowed_modules=("core_science", "pro_calibration", "heritage_compliance_kaas", "imageqa_pro"),
    )

    # 1. ImageQA Evolution session
    s_iq = engine.open_session(
        user_subject="iq_agent",
        user_id="00000000-0000-0000-0000-000000000010",
        client_id="iq_client",
        role="agent",
        app_id="imageqa_evo",
        app_version="0.1.0",
        capability_digest="",
        exposure_ctx=ctx,
    )
    sid_iq = s_iq["session_id"]
    found_iq = engine.find_procedure(sid_iq, "ImageQA conformity guide report")
    assert found_iq["matches"][0]["goal_id"] == "GOL-100001"
    plan_iq = engine.plan(sid_iq, "GOL-100001")
    assert plan_iq["simulation_completed"] is True
    # Fail-closed check: without imageqa.roi_saved=True, RUL-100001 blocks
    chk = engine.evaluate(sid_iq, rule_ids=["RUL-100001"], metrics={})
    assert chk["verdict"] == "INCONCLUSIVE"
    chk_ok = engine.evaluate(sid_iq, rule_ids=["RUL-100001"], metrics={"imageqa.roi_saved": True})
    assert chk_ok["verdict"] == "PASS"

    # 2. Scientific RAW Machine session
    s_sr = engine.open_session(
        user_subject="sr_agent",
        user_id="00000000-0000-0000-0000-000000000011",
        client_id="sr_client",
        role="agent",
        app_id="scientific_raw",
        app_version="0.1.0",
        capability_digest="",
        exposure_ctx=ctx,
    )
    sid_sr = s_sr["session_id"]
    found_sr = engine.find_procedure(sid_sr, "Scientific RAW linear export")
    assert found_sr["matches"][0]["goal_id"] == "GOL-200001"
    plan_sr = engine.plan(sid_sr, "GOL-200001")
    assert plan_sr["simulation_completed"] is True
    sr_eval = engine.evaluate(
        sid_sr,
        rule_ids=["RUL-200001"],
        metrics={"raw.capture_conditions_audited": True, "raw.develop_recipe_audited": True},
    )
    assert sr_eval["verdict"] == "PASS"


def test_glossary_and_graduated_review_channel() -> None:
    glossary = default_m9_glossary()
    draft = {
        "entity_id": "GOL-100001",
        "version": "1.0.0",
        "field": "label",
        "lang": "es",
        "text": "Ejecutar análisis en ROI",
        "method": "machine_draft",
    }
    promoted = glossary.promote_translation(
        draft,
        target_method="human",
        reviewer="jose",
        reviewed_at="2026-12-13T21:15:00Z",
        source_en="Run analysis on ROI",
    )
    assert promoted["method"] == "human"

    bad = glossary.validate_translation(
        source_en="Run Delta-E",
        translated_text="Ejecutar delta e español",
        lang="es",
    )
    assert bad  # deprecated term flagged


def test_v1_l2_l3_migration_if_v1_present() -> None:
    if not Path(DEFAULT_V1_ROOT).exists():
        pytest.skip("Legacy v1 repo not present")
    res = migrate_v1_pending_to_canonical_en(DEFAULT_V1_ROOT)
    assert res["canonical_lang_policy"] == "en_only_retired_es"
    assert res["migrated_entity_count"] == 8
    assert all(e["canonical_lang"] == "en" for e in res["migrated_entities"])


def test_rules_of_other_apps_do_not_block_a_session() -> None:
    """Regression: imageqa/scientific_raw safety rules must not evaluate in camera sessions."""
    bundle, vocab = build_multiapp_bundle()
    engine = MetronEngine(InMemoryBundleBackend(bundle, vocab=vocab))
    ctx = ExposureContext(
        channel="production",
        allowed_visibilities=("public", "licensed"),
        allowed_modules=("core_science", "pro_calibration", "heritage_compliance_kaas"),
    )
    opened = engine.open_session(
        user_subject="cam_agent",
        user_id="00000000-0000-0000-0000-000000000012",
        client_id="cam_client",
        role="agent",
        app_id="camera_calibration",
        app_version="0.1.0",
        capability_digest="",
        exposure_ctx=ctx,
    )
    sid = opened["session_id"]
    plan = engine.plan(sid, "GOL-000001")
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
    res = engine.validate_plan(sid, plan_id=plan["plan_id"])
    assert res["blocking_rules"] == []
    assert res["verdict"] == "valid"
