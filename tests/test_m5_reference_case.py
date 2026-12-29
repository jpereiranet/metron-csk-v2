"""Tests for M5 curated rules, standards, diagnostics, goals, methods, and v1 seed importer."""

from __future__ import annotations

from pathlib import Path

import pytest

from metron_csk.catalog_knowledge import build_reference_bundle
from metron_csk.logic import (
    ComplianceVerdict,
    OnUnknownPolicy,
    RuleScope,
    RuleSpec,
    Severity,
    evaluate_compliance,
)
from metron_csk.logic.method_simulation import simulate_method_entity
from metron_csk.store.validator import validate_release_bundle
from scripts.import_v1_seed_rules import DEFAULT_V1_ROOT, import_v1_seeds


def test_m5_reference_bundle_validates_cleanly() -> None:
    bundle, manifest, _vocab = build_reference_bundle()
    issues = validate_release_bundle(bundle, manifest=manifest)
    assert issues == []


def test_m5_methods_simulate_from_initial_state() -> None:
    bundle, _manifest, vocab = build_reference_bundle()
    methods = {e["entity_id"]: e for e in bundle["entities"] if e["kind"] == "method"}
    assert set(methods) == {"MTH-000001", "MTH-000002"}

    sim1 = simulate_method_entity(methods["MTH-000001"], {}, vocab)
    assert sim1.completed is True
    assert sim1.blocked_at is None
    assert sim1.final_facts["profile_exported"] is True

    sim2 = simulate_method_entity(methods["MTH-000002"], {}, vocab)
    assert sim2.completed is True
    assert sim2.blocked_at is None
    assert sim2.final_facts["measurements_sampled"] is True


def test_the_chart_can_be_confirmed_by_hand_when_detection_finds_nothing() -> None:
    """Regression: confirmation required ``target_detected``, which manual corner marking never sets."""
    bundle, _manifest, vocab = build_reference_bundle()
    method = next(e for e in bundle["entities"] if e["entity_id"] == "MTH-000001")
    detect = next(s for s in method["body"]["steps"] if s["step_id"] == "s02_detect")
    detect["effects"] = [{"var": "target_detected", "set": False}]

    sim = simulate_method_entity(method, {}, vocab)
    assert sim.blocked_at is None
    assert sim.final_facts["target_geometry_confirmed"] is True


def test_m5_compliance_rules_fail_closed_and_evaluate() -> None:
    bundle, _manifest, _vocab = build_reference_bundle()
    rules_by_id = {e["entity_id"]: e for e in bundle["entities"] if e["kind"] == "rule"}

    iso_specs = []
    for rid in ("RUL-000009", "RUL-000010"):
        ent = rules_by_id[rid]
        body = ent["body"]
        assert body["scope"] == "compliance"
        assert body["on_unknown"] == "block"
        iso_specs.append(
            RuleSpec(
                entity_id=rid,
                version=ent["version"],
                scope=RuleScope(body["scope"]),
                predicate=body["predicate"],
                on_true=body["on_true"],
                on_false=body["on_false"],
                on_unknown=OnUnknownPolicy(body["on_unknown"]),
                severity=Severity(body["severity"]),
                std_entity=body["std_entity"],
            )
        )

    # Missing facts -> INCONCLUSIVE (never PASS)
    rep_missing = evaluate_compliance(iso_specs, {})
    assert rep_missing.verdict == ComplianceVerdict.INCONCLUSIVE

    # Passing ISO 19264-1 Level A facts -> PASS
    rep_pass = evaluate_compliance(
        iso_specs,
        {
            "delta_e00_p95": 1.6,
            "illuminant_declared": True,
            "observer_declared": True,
            "uniformity_delta_l_max": 2.4,
        },
    )
    assert rep_pass.verdict == ComplianceVerdict.PASS

    # Failing uniformity -> FAIL
    rep_fail = evaluate_compliance(
        iso_specs,
        {
            "delta_e00_p95": 1.6,
            "illuminant_declared": True,
            "observer_declared": True,
            "uniformity_delta_l_max": 4.2,
        },
    )
    assert rep_fail.verdict == ComplianceVerdict.FAIL


def test_v1_seed_importer_if_v1_present() -> None:
    if not Path(DEFAULT_V1_ROOT).exists():
        pytest.skip("Legacy metron-csk repo not present on this machine")
    bundle, report = import_v1_seeds(DEFAULT_V1_ROOT)
    assert report["imported_count"] == 19
    assert report["skipped_count"] == 8
    diags = [e for e in bundle["entities"] if e["kind"] == "diagnostic"]
    cause_sets = {tuple(d["body"]["causes"]) for d in diags}
    assert len(cause_sets) == len(diags)
