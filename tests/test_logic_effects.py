"""Tests for typed effects and step/plan simulation (M1)."""

from __future__ import annotations

from metron_csk.logic import (
    ClearEffect,
    OnUnknownPolicy,
    RuleScope,
    RuleSpec,
    SetEffect,
    SimulatedStep,
    StateVar,
    StateVocabulary,
    StepStatus,
    ValueType,
    apply_effects,
    parse_effect,
    simulate_steps,
    validate_effect_against_vocabulary,
)


def _workflow_vocab() -> StateVocabulary:
    return StateVocabulary(
        [
            StateVar("source_kind", ValueType.ENUM, enum_values=("RAW", "TIFF")),
            StateVar("raw_loaded", ValueType.BOOL),
            StateVar("target_detected", ValueType.BOOL),
            StateVar("target_confirmed", ValueType.BOOL),
            StateVar("fusion_done", ValueType.BOOL),
            StateVar("profile_exported", ValueType.BOOL),
            StateVar("capture_count", ValueType.INT, min_value=1),
            StateVar("temp_preview_path", ValueType.PATH),
        ]
    )


def test_parse_and_validate_effects() -> None:
    vocab = _workflow_vocab()
    e1 = parse_effect({"var": "raw_loaded", "set": True})
    e2 = parse_effect({"var": "temp_preview_path", "clear": True})
    assert e1 == SetEffect("raw_loaded", True)
    assert e2 == ClearEffect("temp_preview_path")
    assert validate_effect_against_vocabulary(e1, vocab) == []
    assert validate_effect_against_vocabulary(e2, vocab) == []

    # Invalid var and domain mismatch caught
    assert len(validate_effect_against_vocabulary({"var": "unknown_x", "set": 1}, vocab)) == 1
    assert len(validate_effect_against_vocabulary({"var": "source_kind", "set": "JPEG"}, vocab)) == 1
    assert len(validate_effect_against_vocabulary({"var": "capture_count", "set": 0}, vocab)) == 1


def test_apply_effects_is_immutable() -> None:
    vocab = _workflow_vocab()
    initial = {"source_kind": "RAW", "temp_preview_path": "/tmp/a.png"}
    nxt, errs = apply_effects(
        initial,
        [
            SetEffect("raw_loaded", True),
            ClearEffect("temp_preview_path"),
        ],
        vocab=vocab,
    )
    assert errs == []
    assert nxt["raw_loaded"] is True
    assert "temp_preview_path" not in nxt
    assert "raw_loaded" not in initial
    assert "temp_preview_path" in initial


def test_simulate_steps_propagates_effects_and_skips_optional_guard() -> None:
    vocab = _workflow_vocab()
    steps = [
        SimulatedStep(
            step_id="load_raw",
            rules=(
                RuleSpec(
                    "RUL-LOAD",
                    "1",
                    RuleScope.PRECONDITION,
                    {"op": "in", "var": "source_kind", "values": ["RAW", "TIFF"]},
                    "allow",
                    "block",
                    OnUnknownPolicy.ASK,
                ),
            ),
            effects=(SetEffect("raw_loaded", True),),
            acceptance={"op": "eq", "var": "raw_loaded", "value": True},
        ),
        SimulatedStep(
            step_id="fuse_multicapture",
            guard={"op": "ge", "var": "capture_count", "value": 2},
            optional=True,
            rules=(
                RuleSpec(
                    "RUL-FUSE",
                    "1",
                    RuleScope.PRECONDITION,
                    {"op": "eq", "var": "raw_loaded", "value": True},
                    "allow",
                    "block",
                    OnUnknownPolicy.BLOCK,
                ),
            ),
            effects=(SetEffect("fusion_done", True),),
        ),
        SimulatedStep(
            step_id="detect_target",
            effects=(SetEffect("target_detected", True), SetEffect("target_confirmed", True)),
        ),
        SimulatedStep(
            step_id="export_profile",
            rules=(
                RuleSpec(
                    "RUL-EXP",
                    "1",
                    RuleScope.SAFETY,
                    {"op": "eq", "var": "target_confirmed", "value": True},
                    "allow",
                    "block",
                    OnUnknownPolicy.BLOCK,
                ),
            ),
            effects=(SetEffect("profile_exported", True),),
        ),
    ]

    # Single capture: optional fusion skipped, rest completes
    res_single = simulate_steps({"source_kind": "RAW", "capture_count": 1}, steps, vocab)
    assert res_single.completed is True
    assert res_single.blocked_at is None
    assert [s.status for s in res_single.steps] == [
        StepStatus.APPLIED,
        StepStatus.SKIPPED_BY_GUARD,
        StepStatus.APPLIED,
        StepStatus.APPLIED,
    ]
    assert res_single.final_facts["profile_exported"] is True
    assert "fusion_done" not in res_single.final_facts

    # Missing source_kind -> stops at load_raw with NEEDS_INPUT
    res_missing = simulate_steps({"capture_count": 2}, steps, vocab)
    assert res_missing.completed is False
    assert res_missing.blocked_at == "load_raw"
    assert res_missing.steps[0].status is StepStatus.NEEDS_INPUT
    assert res_missing.missing_vars == ("source_kind",)


def test_simulate_steps_blocks_when_acceptance_contradicted() -> None:
    vocab = _workflow_vocab()
    steps = [
        SimulatedStep(
            step_id="broken_step",
            effects=(SetEffect("raw_loaded", False),),
            acceptance={"op": "eq", "var": "raw_loaded", "value": True},
        )
    ]
    res = simulate_steps({}, steps, vocab)
    assert res.completed is False
    assert res.blocked_at == "broken_step"
    assert res.steps[0].status is StepStatus.BLOCKED
