"""Unit tests for release bundle validation and i18n checks (M2)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from metron_csk.i18n import text_sha256
from metron_csk.store import validate_release_bundle


def build_valid_production_bundle() -> dict[str, Any]:
    """Construct a minimal, valid end-to-end production release bundle."""
    msg_en = "Capture count {capture_count} is below minimum {min_count}."
    msg_es = "El numero de capturas {capture_count} es inferior al minimo {min_count}."
    rpt_header_en = "Calibration summary for {profile_name}"
    rpt_header_es = "Resumen de calibracion para {profile_name}"

    doc_content = "For polarized multicapture, DoLP must not exceed 1.0."
    doc_sha = text_sha256(doc_content)
    doc_es = "Para multicaptura polarizada, el DoLP no debe superar 1.0."

    return {
        "release_id": "rel-2026.12.13-prod",
        "channel": "production",
        "git_sha": "dbfe6e7",
        "capability_digest": "sha256:cap-digest-1",
        "required_user_langs": ["es"],
        "entities": [
            {
                "entity_id": "VAR-000001",
                "kind": "variable",
                "slug": "var-capture-count",
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "published",
                "visibility": "public",
                "exposure": "full",
                "app_ids": ["camera_calibration"],
                "product_modules": [],
                "domains": ["multicapture"],
                "label": "Capture count",
                "summary": "Number of input captures in the session.",
                "body": {
                    "var_name": "capture_count",
                    "value_type": "int",
                    "min_value": 0,
                    "scope": "session",
                    "source": "app_state",
                },
                "review": {"reviewer": "jose", "reviewed_at": "2026-12-13", "verification_level": "verified"},
                "ip_clearance": "proprietary",
            },
            {
                "entity_id": "VAR-000002",
                "kind": "variable",
                "slug": "var-dolp-max",
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "published",
                "visibility": "licensed",
                "exposure": "full",
                "app_ids": ["camera_calibration"],
                "product_modules": ["multicapture_pol"],
                "domains": ["polarization"],
                "label": "Maximum DoLP",
                "summary": "Maximum observed degree of linear polarization.",
                "body": {
                    "var_name": "dolp_max",
                    "value_type": "float",
                    "min_value": 0.0,
                    "unit": "ratio",
                    "scope": "dataset",
                    "source": "tool_output",
                },
                "review": {"reviewer": "jose", "reviewed_at": "2026-12-13", "verification_level": "verified"},
                "ip_clearance": "proprietary",
            },
            {
                "entity_id": "MET-000001",
                "kind": "metric",
                "slug": "met-dolp-max",
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "published",
                "visibility": "public",
                "exposure": "full",
                "app_ids": ["camera_calibration"],
                "product_modules": [],
                "domains": ["polarization"],
                "label": "DoLP maximum",
                "summary": "Peak degree of linear polarization across sampled patches.",
                "body": {"unit": "ratio"},
                "review": {"reviewer": "jose", "reviewed_at": "2026-12-13", "verification_level": "verified"},
                "ip_clearance": "proprietary",
            },
            {
                "entity_id": "CAP-000001",
                "kind": "capability",
                "slug": "cap-multicapture-run-fusion",
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "published",
                "visibility": "public",
                "exposure": "full",
                "app_ids": ["camera_calibration"],
                "product_modules": ["multicapture_pol"],
                "domains": ["multicapture"],
                "label": "Run multicapture fusion",
                "summary": "Fuse normal and polarized captures into a calibrated dataset.",
                "body": {
                    "app_id": "camera_calibration",
                    "tool_name": "multicapture_run_fusion",
                    "app_version_range": ">=0.4.0 <1.0.0",
                    "input_schema": {"type": "object"},
                    "output_schema": {"type": "object"},
                    "autonomy": "reversible",
                    "idempotent": False,
                    "reads_writes": [
                        {"var_name": "capture_count", "mode": "requires"},
                        {"var_name": "dolp_max", "mode": "writes"},
                    ],
                    "outputs": [
                        {"json_path": "$.dolp_max", "var_name": "dolp_max", "metric_id": "MET-000001"}
                    ],
                    "errors": [
                        {"error_code": "INSUFFICIENT_CAPTURES", "meaning": "Fewer than 2 captures supplied."}
                    ],
                },
                "review": {"reviewer": "jose", "reviewed_at": "2026-12-13", "verification_level": "verified"},
                "ip_clearance": "proprietary",
            },
            {
                "entity_id": "STD-000001",
                "kind": "standard",
                "slug": "std-stokes-physics",
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "published",
                "visibility": "public",
                "exposure": "full",
                "app_ids": ["camera_calibration"],
                "product_modules": [],
                "domains": ["polarization"],
                "label": "Stokes physical bounds",
                "summary": "Physical consistency bounds for linear polarization measurements.",
                "body": {"code": "STOKES-PHYS"},
                "review": {"reviewer": "jose", "reviewed_at": "2026-12-13", "verification_level": "verified"},
                "ip_clearance": "public_standard",
            },
            {
                "entity_id": "RUL-000001",
                "kind": "rule",
                "slug": "rul-min-captures",
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "published",
                "visibility": "public",
                "exposure": "full",
                "app_ids": ["camera_calibration"],
                "product_modules": [],
                "domains": ["multicapture"],
                "label": "Minimum capture count",
                "summary": "Requires at least two captures for multicapture fusion.",
                "body": {
                    "scope": "precondition",
                    "predicate": {"op": "ge", "var": "capture_count", "value": 2},
                    "on_true": "proceed",
                    "on_false": "block_fusion",
                    "on_unknown": "ask",
                    "severity": "block",
                    "message_key": "min_captures",
                    "message_template": msg_en,
                    "std_entity": "STD-000001",
                    "grounds": ["CLM-000001"],
                },
                "review": {"reviewer": "jose", "reviewed_at": "2026-12-13", "verification_level": "verified"},
                "ip_clearance": "proprietary",
            },
            {
                "entity_id": "RUL-000002",
                "kind": "rule",
                "slug": "rul-dolp-physical-bound",
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "published",
                "visibility": "licensed",
                "exposure": "eval_only",
                "app_ids": ["camera_calibration"],
                "product_modules": ["multicapture_pol"],
                "domains": ["polarization"],
                "label": "DoLP physical upper bound",
                "summary": "Validates physical polarization upper limit.",
                "body": {
                    "scope": "compliance",
                    "predicate": {"op": "le", "var": "dolp_max", "value": 1.0},
                    "on_true": "record_pass",
                    "on_false": "flag_unphysical_dolp",
                    "on_unknown": "block",
                    "severity": "block",
                    "message_key": "dolp_bound",
                    "message_template": msg_en,
                    "std_entity": "STD-000001",
                    "grounds": ["CLM-000001"],
                },
                "review": {"reviewer": "jose", "reviewed_at": "2026-12-13", "verification_level": "verified"},
                "ip_clearance": "proprietary",
            },
            {
                "entity_id": "GOL-000001",
                "kind": "goal",
                "slug": "gol-polarized-profile",
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "published",
                "visibility": "public",
                "exposure": "full",
                "app_ids": ["camera_calibration"],
                "product_modules": ["multicapture_pol"],
                "domains": ["multicapture"],
                "label": "Generate profile from polarized multicapture",
                "summary": "Produce a camera color profile from normal and polarized captures.",
                "body": {
                    "app_id": "camera_calibration",
                    "intent_keywords": ["multicapture", "polarized", "profile"],
                    "example_requests": ["Create DCP profile from normal and polarized captures"],
                    "required_context": {"capture_count": "int"},
                    "output_kinds": ["DCP"],
                },
                "review": {"reviewer": "jose", "reviewed_at": "2026-12-13", "verification_level": "verified"},
                "ip_clearance": "proprietary",
            },
            {
                "entity_id": "RPT-000001",
                "kind": "report_template",
                "slug": "rpt-calibration-summary",
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "published",
                "visibility": "public",
                "exposure": "full",
                "app_ids": ["camera_calibration"],
                "product_modules": [],
                "domains": ["multicapture"],
                "label": "Calibration report template",
                "summary": "Structured report template for calibration quality.",
                "body": {
                    "sections": ["summary", "limitations"],
                    "i18n_fields": {"header": rpt_header_en},
                },
                "review": {"reviewer": "jose", "reviewed_at": "2026-12-13", "verification_level": "verified"},
                "ip_clearance": "proprietary",
            },
            {
                "entity_id": "MTH-000001",
                "kind": "method",
                "slug": "mth-polarized-fusion",
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "published",
                "visibility": "public",
                "exposure": "full",
                "app_ids": ["camera_calibration"],
                "product_modules": ["multicapture_pol"],
                "domains": ["multicapture"],
                "label": "Polarized multicapture fusion method",
                "summary": "Procedure for fusing normal and polarized captures.",
                "body": {
                    "goal_entity": "GOL-000001",
                    "applicability": {"op": "ge", "var": "capture_count", "value": 2},
                    "origin": "curated",
                    "report_template": "RPT-000001",
                    "steps": [
                        {
                            "step_id": "fuse",
                            "step_kind": "capability",
                            "intent": "Run fusion",
                            "capability_any_of": ["CAP-000001"],
                            "guard": {"op": "ge", "var": "capture_count", "value": 2},
                            "effects": [{"var": "dolp_max", "set": 0.45}],
                            "acceptance": {"op": "le", "var": "dolp_max", "value": 1.0},
                        }
                    ],
                    "edges": [],
                },
                "review": {"reviewer": "jose", "reviewed_at": "2026-12-13", "verification_level": "verified"},
                "ip_clearance": "proprietary",
            },
        ],
        "relations": [
            {"src_id": "MTH-000001", "rel_type": "satisfies", "dst_id": "GOL-000001"},
            {"src_id": "RUL-000002", "rel_type": "enforces", "dst_id": "STD-000001"},
        ],
        "documents": [
            {
                "document_id": "DOC-000001",
                "version": "1.0.0",
                "layer": "L3",
                "doc_type": "atbd",
                "canonical_lang": "en",
                "status": "published",
                "visibility": "public",
                "product_modules": [],
                "source_id": "SRC-000001",
                "verification_level": "verified",
                "frontmatter": {"title": "Polarized Multicapture ATBD"},
            }
        ],
        "chunks": [
            {
                "chunk_id": "CHK-000001-en",
                "document_id": "DOC-000001",
                "doc_version": "1.0.0",
                "anchor_id": "physical_bounds",
                "language": "en",
                "ordinal": 1,
                "content": doc_content,
                "printed_locator": "§3, p. 12",
            },
            {
                "chunk_id": "CHK-000001-es",
                "document_id": "DOC-000001",
                "doc_version": "1.0.0",
                "anchor_id": "physical_bounds",
                "language": "es",
                "translation_of": "CHK-000001-en",
                "translated_from_sha": doc_sha,
                "ordinal": 1,
                "content": doc_es,
                "printed_locator": "§3, p. 12",
            },
        ],
        "claims": [
            {
                "claim_id": "CLM-000001",
                "chunk_id": "CHK-000001-en",
                "claim_kind": "threshold",
                "canonical_lang": "en",
                "statement": "Degree of linear polarization (DoLP) cannot physically exceed 1.0.",
                "locator": "§3, eq. (4), p. 12",
                "verification_level": "verified",
            }
        ],
        "translations": [
            {
                "entity_id": "RUL-000001",
                "version": "1.0.0",
                "field": "message_template",
                "lang": "es",
                "text": msg_es,
                "translated_from_sha": text_sha256(msg_en),
                "method": "human",
                "reviewer": "jose",
                "glossary_version": "gv1",
            },
            {
                "entity_id": "RUL-000002",
                "version": "1.0.0",
                "field": "message_template",
                "lang": "es",
                "text": msg_es,
                "translated_from_sha": text_sha256(msg_en),
                "method": "human",
                "reviewer": "jose",
                "glossary_version": "gv1",
            },
            {
                "entity_id": "RPT-000001",
                "version": "1.0.0",
                "field": "header",
                "lang": "es",
                "text": rpt_header_es,
                "translated_from_sha": text_sha256(rpt_header_en),
                "method": "human",
                "reviewer": "jose",
                "glossary_version": "gv1",
            },
        ],
        "glossary": [
            {
                "term_id": "degree_of_linear_polarization",
                "entity_id": "MET-000001",
                "lang": "en",
                "term": "DoLP",
                "kind": "abbreviation",
            }
        ],
        "aliases": [
            {"entity_id": "MET-000001", "lang": "es", "alias": "grado de polarizacion lineal"}
        ],
    }


def test_valid_production_bundle_passes() -> None:
    assert validate_release_bundle(build_valid_production_bundle()) == []


def test_dangling_relation_blocks_release() -> None:
    bundle = deepcopy(build_valid_production_bundle())
    bundle["relations"].append({"src_id": "MTH-000001", "rel_type": "uses", "dst_id": "CAP-999999"})
    issues = validate_release_bundle(bundle)
    assert any(i.code == "dangling_reference" for i in issues)


def test_unknown_variable_in_rule_blocks_release() -> None:
    bundle = deepcopy(build_valid_production_bundle())
    bundle["entities"][5]["body"]["predicate"] = {"op": "eq", "var": "undeclared_x", "value": 1}
    issues = validate_release_bundle(bundle)
    assert any(i.code == "unknown_variable" for i in issues)


def test_draft_entity_in_production_blocks_release() -> None:
    bundle = deepcopy(build_valid_production_bundle())
    bundle["entities"][5]["status"] = "draft"
    issues = validate_release_bundle(bundle)
    assert any(i.code == "unreviewed_status" for i in issues)


def test_non_english_canonical_in_production_blocks_release() -> None:
    bundle = deepcopy(build_valid_production_bundle())
    bundle["entities"][5]["canonical_lang"] = "es"
    issues = validate_release_bundle(bundle)
    assert any(i.code == "non_canonical_lang" for i in issues)


def test_unverified_claim_in_production_blocks_release() -> None:
    bundle = deepcopy(build_valid_production_bundle())
    bundle["claims"][0]["verification_level"] = "pending_visual_check"
    issues = validate_release_bundle(bundle)
    assert any(i.code == "unverified_claim" for i in issues)


def test_stale_translation_blocks_release() -> None:
    bundle = deepcopy(build_valid_production_bundle())
    bundle["translations"][0]["translated_from_sha"] = "0" * 64
    issues = validate_release_bundle(bundle)
    assert any(i.code == "stale_translation" for i in issues)


def test_placeholder_mismatch_blocks_release() -> None:
    bundle = deepcopy(build_valid_production_bundle())
    bundle["translations"][0]["text"] = "Numero de capturas {capture_count} insuficiente."
    issues = validate_release_bundle(bundle)
    assert any(i.code == "placeholder_mismatch" for i in issues)


def test_machine_draft_user_translation_blocked_in_production() -> None:
    bundle = deepcopy(build_valid_production_bundle())
    bundle["translations"][0]["method"] = "machine_draft"
    issues = validate_release_bundle(bundle)
    assert any(i.code == "unreviewed_user_translation" for i in issues)
