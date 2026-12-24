"""Tests for MCP capability manifest, coverage, semver compatibility, and vocabulary (M3)."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from metron_csk.capabilities import (
    build_manifest_from_descriptors,
    check_app_version_compatibility,
    check_manifest_coverage,
    compute_capability_digest,
    ingest_manifest,
    is_version_compatible,
    load_vocabulary_yaml,
    parse_semver,
    validate_manifest,
)
from metron_csk.store import validate_release_bundle

VOCAB_PATH = (
    Path(__file__).resolve().parents[1]
    / "knowledge"
    / "vocabularies"
    / "camera_calibration.state_vars.yaml"
)
REAL_MANIFEST_PATH = (
    Path(__file__).resolve().parents[1]
    / "knowledge"
    / "contracts"
    / "camera_calibration.manifest.json"
)


def _sample_descriptors() -> list[dict[str, Any]]:
    return [
        {
            "name": "get_session_overview",
            "description": "Return full session status, manual gates, and loaded artifacts.",
            "stage": "overview",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
            "annotations": {"readOnlyHint": True, "idempotentHint": True},
        },
        {
            "name": "detect_stage_02_target",
            "description": "Detect ColorChecker target geometry in preview image.",
            "stage": "raw_target",
            "inputSchema": {
                "type": "object",
                "properties": {"auto_confirm": {"type": "boolean"}},
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": False, "idempotentHint": False},
        },
        {
            "name": "multicapture_run_fusion",
            "description": "Run polarized multicapture fusion on the Panel 4b queue.",
            "stage": "multicapture",
            "inputSchema": {
                "type": "object",
                "properties": {"method_id": {"type": "string"}},
                "required": ["method_id"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": False, "idempotentHint": False},
        },
    ]


def _sample_annotations() -> dict[str, dict[str, Any]]:
    return {
        "get_session_overview": {
            "autonomy": "read_only",
            "reads_writes": [
                {"var_name": "workflow_mode", "mode": "reads"},
                {"var_name": "raw_loaded", "mode": "reads"},
                {"var_name": "target_geometry_confirmed", "mode": "reads"},
            ],
            "outputs": [
                {"json_path": "$.data.workflow_mode", "var_name": "workflow_mode"},
                {"json_path": "$.data.target_detected", "var_name": "target_detected"},
            ],
            "errors": [],
        },
        "detect_stage_02_target": {
            "autonomy": "reversible",
            "reads_writes": [
                {"var_name": "raw_loaded", "mode": "requires"},
                {"var_name": "target_detected", "mode": "writes"},
            ],
            "outputs": [
                {"json_path": "$.data.detected_count", "var_name": "result.detected_count"},
            ],
            "errors": [
                {"error_code": "TARGET_NOT_FOUND", "meaning": "No color target corners detected."}
            ],
        },
        "multicapture_run_fusion": {
            "autonomy": "reversible",
            "product_modules": ["multicapture_pol"],
            "reads_writes": [
                {"var_name": "capture_count", "mode": "requires"},
                {"var_name": "fusion_done", "mode": "writes"},
                {"var_name": "dolp_max", "mode": "writes"},
            ],
            "outputs": [
                {"json_path": "$.data.dolp_max", "var_name": "dolp_max"},
            ],
            "errors": [
                {"error_code": "INSUFFICIENT_CAPTURES", "meaning": "Need at least 2 captures."}
            ],
        },
    }


def test_load_camera_calibration_vocabulary() -> None:
    vocab, var_entities = load_vocabulary_yaml(VOCAB_PATH)
    assert len(vocab) >= 40
    assert "raw_loaded" in vocab
    assert "manual_gates.autonomous_pipeline_unlocked" in vocab
    assert "capture.polarization" in vocab
    assert "workflow_mode" in vocab
    assert len(var_entities) == len(vocab)

    issues = validate_release_bundle(
        {
            "release_id": "rel-vocab-check",
            "channel": "staging",
            "entities": var_entities,
        }
    )
    assert issues == []


def test_semver_and_version_ranges() -> None:
    assert parse_semver("0.1.0") < parse_semver("0.2.0")
    assert parse_semver("1.0.0-alpha.1") < parse_semver("1.0.0")
    assert is_version_compatible("0.1.3", ">=0.1.0 <0.2.0") is True
    assert is_version_compatible("0.2.0", ">=0.1.0 <0.2.0") is False
    assert is_version_compatible("0.1.5", "^0.1.0") is True
    assert is_version_compatible("0.2.0", "^0.1.0") is False
    assert is_version_compatible("1.4.2", "^1.2.0") is True
    assert is_version_compatible("2.0.0", "^1.2.0") is False
    assert is_version_compatible("1.2.9", "~1.2.3") is True
    assert is_version_compatible("1.3.0", "~1.2.3") is False
    assert is_version_compatible("0.1.0", "*") is True

    with pytest.raises(ValueError):
        parse_semver("not-semver")
    with pytest.raises(ValueError):
        is_version_compatible("0.1.0", "")


def test_manifest_validation_ingestion_coverage_and_drift() -> None:
    vocab, var_entities = load_vocabulary_yaml(VOCAB_PATH)
    manifest = build_manifest_from_descriptors(
        app_id="camera_calibration",
        app_version="0.1.0",
        descriptors=_sample_descriptors(),
        annotations=_sample_annotations(),
    )
    assert validate_manifest(manifest, vocab=vocab) == []

    # Tampered digest fails validation
    bad_digest = deepcopy(manifest)
    bad_digest["capability_digest"] = "sha256:" + ("0" * 64)
    assert any("capability_digest mismatch" in err for err in validate_manifest(bad_digest, vocab=vocab))

    # Unknown state_var fails validation
    bad_var = deepcopy(manifest)
    bad_var["tools"][0]["reads_writes"].append({"var_name": "nonexistent_var", "mode": "reads"})
    bad_var["capability_digest"] = compute_capability_digest(bad_var["tools"])
    assert any("unknown state_var" in err for err in validate_manifest(bad_var, vocab=vocab))

    # Ingest to CAP-* entities and validate full release bundle with manifest coverage
    cap_entities = ingest_manifest(
        manifest,
        vocab,
        cap_id_map={"get_session_overview": "CAP-000010"},
        status="published",
    )
    assert len(cap_entities) == 3
    by_tool = {e["body"]["tool_name"]: e for e in cap_entities}
    assert by_tool["get_session_overview"]["entity_id"] == "CAP-000010"
    assert by_tool["detect_stage_02_target"]["body"]["app_version_range"] == ">=0.1.0 <0.2.0"

    cov = check_manifest_coverage(manifest, cap_entities)
    assert cov.ok is True
    assert check_app_version_compatibility("0.1.5", cap_entities) == []
    assert len(check_app_version_compatibility("0.2.0", cap_entities)) == 3

    # Full release bundle passes with matching manifest
    bundle = {
        "release_id": "rel-m3-prod",
        "channel": "production",
        "required_user_langs": [],
        "entities": [
            *[{**e, "status": "published"} for e in var_entities],
            *[{**e, "status": "published"} for e in cap_entities],
        ],
    }
    assert validate_release_bundle(bundle, manifest=manifest) == []

    # Signature change in application makes coverage & release validation fail
    changed_manifest = deepcopy(manifest)
    changed_manifest["tools"][0]["input_schema"] = {
        "type": "object",
        "properties": {"verbose": {"type": "boolean"}},
        "additionalProperties": False,
    }
    changed_manifest["capability_digest"] = compute_capability_digest(changed_manifest["tools"])
    drift = check_manifest_coverage(changed_manifest, cap_entities)
    assert drift.ok is False
    assert drift.signature_mismatches[0].differing_fields == ("input_schema",)
    rel_issues = validate_release_bundle(bundle, manifest=changed_manifest)
    assert any(i.code == "manifest_signature_drift" for i in rel_issues)

    # Extra tool in manifest without CAP fails coverage
    extra_manifest = deepcopy(manifest)
    extra_manifest["tools"].append(
        {
            "tool_name": "new_unmapped_tool",
            "description": "New tool added in app.",
            "stage": "general",
            "read_only": True,
            "autonomy": "read_only",
            "idempotent": True,
            "input_schema": {"type": "object"},
            "output_schema": {"type": "object"},
            "reads_writes": [],
            "outputs": [],
            "errors": [],
        }
    )
    extra_manifest["capability_digest"] = compute_capability_digest(extra_manifest["tools"])
    missing_cov = check_manifest_coverage(extra_manifest, cap_entities)
    assert missing_cov.ok is False
    assert missing_cov.missing_in_csk == ("new_unmapped_tool",)


def test_real_camera_calibration_manifest_ingests_cleanly() -> None:
    if not REAL_MANIFEST_PATH.is_file():
        pytest.skip("Real exported camera_calibration manifest not present in knowledge/contracts/")

    vocab, var_entities = load_vocabulary_yaml(VOCAB_PATH)
    manifest = json.loads(REAL_MANIFEST_PATH.read_text(encoding="utf-8"))
    assert validate_manifest(manifest, vocab=vocab) == []
    assert len(manifest["tools"]) == 29

    cap_entities = ingest_manifest(manifest, vocab, status="draft")
    assert len(cap_entities) == 29
    assert check_manifest_coverage(manifest, cap_entities).ok is True

    issues = validate_release_bundle(
        {
            "release_id": "rel-real-manifest-staging",
            "channel": "staging",
            "entities": [*var_entities, *cap_entities],
        },
        manifest=manifest,
    )
    assert issues == []
    assert "ui_catalog" in manifest
    assert manifest["ui_catalog"]["default_lang"] == "en"
    assert "es" in manifest["ui_catalog"]["supported_langs"]
    assert len(manifest["ui_catalog"]["elements"]) >= 1100
    assert any(t.get("ui_element_ids") for t in manifest["tools"])


def test_ui_catalog_and_ui_element_ids_validation() -> None:
    vocab, _ = load_vocabulary_yaml(VOCAB_PATH)
    sample_ui_catalog = {
        "default_lang": "en",
        "supported_langs": ["en", "es"],
        "elements": [
            {
                "ui_id": "multicapture.run_btn",
                "context": "MulticapturePanel",
                "stage_key": "multicapture",
                "kind": "action_button",
                "label_en": "Run fusion",
                "translations": {"es": "Ejecutar fusión"},
                "mcp_tools": ["multicapture_run_fusion"],
            }
        ],
    }
    annotations = _sample_annotations()
    annotations["multicapture_run_fusion"]["ui_element_ids"] = ["multicapture.run_btn"]

    valid = build_manifest_from_descriptors(
        app_id="camera_calibration",
        app_version="0.1.0",
        descriptors=_sample_descriptors(),
        annotations=annotations,
        ui_catalog=sample_ui_catalog,
    )
    assert validate_manifest(valid, vocab=vocab) == []

    missing_es = deepcopy(valid)
    missing_es["ui_catalog"]["elements"][0]["translations"] = {}
    assert any(
        "missing translation for 'multicapture.run_btn'" in e
        for e in validate_manifest(missing_es, vocab=vocab)
    )

    unknown_tool_ref = deepcopy(valid)
    unknown_tool_ref["ui_catalog"]["elements"][0]["mcp_tools"] = ["nonexistent_tool"]
    assert any(
        "unknown tool 'nonexistent_tool'" in e
        for e in validate_manifest(unknown_tool_ref, vocab=vocab)
    )

    unknown_ui_ref = deepcopy(valid)
    unknown_ui_ref["tools"][0]["ui_element_ids"] = ["missing.widget"]
    assert any(
        "unknown ui_id 'missing.widget'" in e
        for e in validate_manifest(unknown_ui_ref, vocab=vocab)
    )

    dup_ui_id = deepcopy(valid)
    dup_ui_id["ui_catalog"]["elements"].append(deepcopy(dup_ui_id["ui_catalog"]["elements"][0]))
    assert any(
        "duplicate ui_id 'multicapture.run_btn'" in e
        for e in validate_manifest(dup_ui_id, vocab=vocab)
    )
