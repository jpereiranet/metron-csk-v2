"""Evaluator operator coverage, vocabulary checks, and v1 regression tests (M1)."""

from __future__ import annotations

import math

import pytest

from metron_csk.logic import (
    ComplianceVerdict,
    OnUnknownPolicy,
    RuleOutcome,
    RuleScope,
    RuleSpec,
    Severity,
    StateVar,
    StateVocabulary,
    TruthValue,
    ValueType,
    evaluate_compliance,
    evaluate_predicate,
    evaluate_rule,
    extract_predicate_vars,
    validate_predicate_against_vocabulary,
)


def _sample_vocab() -> StateVocabulary:
    return StateVocabulary(
        [
            StateVar(
                "workflow_mode",
                ValueType.ENUM,
                enum_values=("RAW_TO_DCP", "MULTICAPTURE_POLARIZED", "ICC_PROFILE"),
            ),
            StateVar(
                "target_layout",
                ValueType.ENUM,
                enum_values=("classic", "colorchecker_sg", "it8"),
            ),
            StateVar(
                "source_kind",
                ValueType.ENUM,
                enum_values=("RAW", "TIFF", "DNG"),
            ),
            StateVar("capture_count", ValueType.INT, min_value=0),
            StateVar("saturated", ValueType.BOOL),
            StateVar("raw_loaded", ValueType.BOOL),
            StateVar("dolp_max", ValueType.FLOAT, min_value=0.0, max_value=1.0, unit="ratio"),
            StateVar("result.detected_count", ValueType.INT, min_value=0),
            StateVar("captures", ValueType.LIST),
            StateVar("captures.clipped_ratio", ValueType.FLOAT, min_value=0.0, max_value=1.0),
            StateVar(
                "capture.polarization",
                ValueType.ENUM,
                enum_values=("normal", "polarized"),
            ),
            StateVar("dark_frame_path", ValueType.PATH),
        ]
    )


def test_design_section_7_example_predicate() -> None:
    vocab = _sample_vocab()
    pred = {
        "op": "and",
        "args": [
            {"op": "eq", "var": "workflow_mode", "value": "RAW_TO_DCP"},
            {"op": "in", "var": "target_layout", "values": ["classic", "colorchecker_sg"]},
            {"op": "ge", "var": "capture_count", "value": 2},
            {"op": "exists_distinct", "var": "capture.polarization", "min": 2},
        ],
    }
    assert validate_predicate_against_vocabulary(pred, vocab) == []
    assert extract_predicate_vars(pred) == frozenset(
        {"workflow_mode", "target_layout", "capture_count", "capture.polarization"}
    )

    facts_ok = {
        "workflow_mode": "RAW_TO_DCP",
        "target_layout": "classic",
        "capture_count": 2,
        "capture": [{"polarization": "normal"}, {"polarization": "polarized"}],
    }
    res_ok = evaluate_predicate(pred, facts_ok, vocab=vocab)
    assert res_ok.truth is TruthValue.TRUE
    assert res_ok.missing_vars == ()
    assert len(res_ok.children) == 4
    assert res_ok.to_dict()["truth"] == "true"

    # Missing polarization yields UNKNOWN with exact missing var
    facts_partial = {
        "workflow_mode": "RAW_TO_DCP",
        "target_layout": "classic",
        "capture_count": 2,
    }
    res_unknown = evaluate_predicate(pred, facts_partial, vocab=vocab)
    assert res_unknown.truth is TruthValue.UNKNOWN
    assert res_unknown.missing_vars == ("capture.polarization",)

    # Only normal captures -> exists_distinct count=1 < 2 -> FALSE
    facts_single_pol = {
        **facts_partial,
        "capture": [{"polarization": "normal"}, {"polarization": "normal"}],
    }
    res_false = evaluate_predicate(pred, facts_single_pol, vocab=vocab)
    assert res_false.truth is TruthValue.FALSE


def test_regression_v1_not_in_and_dotted_paths() -> None:
    """Regressions for v1 G1: v1 lacked `not`, `in`, and dotted attribute access."""
    vocab = _sample_vocab()
    pred = {
        "op": "and",
        "args": [
            {"op": "not", "arg": {"op": "eq", "var": "saturated", "value": True}},
            {"op": "in", "var": "source_kind", "values": ["RAW", "TIFF"]},
            {"op": "ge", "var": "result.detected_count", "value": 24},
        ],
    }
    facts = {
        "saturated": False,
        "source_kind": "RAW",
        "result": {"detected_count": 24},
    }
    res = evaluate_predicate(pred, facts, vocab=vocab)
    assert res.truth is TruthValue.TRUE

    # Also test flat dotted key
    facts_flat = {
        "saturated": False,
        "source_kind": "TIFF",
        "result.detected_count": 24,
    }
    assert evaluate_predicate(pred, facts_flat, vocab=vocab).truth is TruthValue.TRUE


def test_regression_v1_errors_never_degrade_to_unknown() -> None:
    """Regressions for v1 G1: malformed predicates, unknown vars, and type mismatches return ERROR."""
    vocab = _sample_vocab()

    # Unknown variable
    bad_var = {"op": "eq", "var": "typo_var", "value": 1}
    res_var = evaluate_predicate(bad_var, {"typo_var": 1}, vocab=vocab)
    assert res_var.truth is TruthValue.ERROR
    assert res_var.error_detail is not None

    # Enum literal out of domain
    bad_enum = {"op": "eq", "var": "source_kind", "value": "JPEG"}
    assert evaluate_predicate(bad_enum, {"source_kind": "RAW"}, vocab=vocab).truth is TruthValue.ERROR

    # Python bool vs int trap (True == 1 in Python)
    bool_as_int = {"op": "eq", "var": "capture_count", "value": True}
    assert evaluate_predicate(bool_as_int, {"capture_count": 1}, vocab=vocab).truth is TruthValue.ERROR
    assert (
        evaluate_predicate({"op": "eq", "var": "x", "value": 1}, {"x": True}).truth is TruthValue.ERROR
    )

    # NaN runtime fact
    nan_res = evaluate_predicate(
        {"op": "lt", "var": "dolp_max", "value": 0.5},
        {"dolp_max": math.nan},
        vocab=vocab,
    )
    assert nan_res.truth is TruthValue.ERROR

    # Scalar traversal across incompatible container
    assert (
        evaluate_predicate({"op": "ge", "var": "result.detected_count", "value": 1}, {"result": 123}).truth
        is TruthValue.ERROR
    )


def test_regression_v1_compliance_never_passes_on_unknown_or_empty() -> None:
    """Regressions for v1 G1: audit_compliance returned PASS when all rules evaluated to unknown."""
    vocab = _sample_vocab()
    rules = [
        RuleSpec(
            entity_id="RUL-000001",
            version="1.0.0",
            scope=RuleScope.COMPLIANCE,
            predicate={"op": "le", "var": "dolp_max", "value": 0.05},
            on_true="record_pass",
            on_false="flag_dolp_excess",
            on_unknown=OnUnknownPolicy.BLOCK,
            severity=Severity.BLOCK,
        ),
        RuleSpec(
            entity_id="RUL-000002",
            version="1.0.0",
            scope=RuleScope.COMPLIANCE,
            predicate={"op": "ge", "var": "result.detected_count", "value": 24},
            on_true="record_pass",
            on_false="flag_incomplete_chart",
            on_unknown=OnUnknownPolicy.ASK,
            severity=Severity.ERROR,
        ),
    ]

    # All unknown -> INCONCLUSIVE (NEVER PASS!)
    report_unknown = evaluate_compliance(rules, {}, vocab=vocab)
    assert report_unknown.verdict is ComplianceVerdict.INCONCLUSIVE
    assert report_unknown.inconclusive_rule_ids == ("RUL-000001", "RUL-000002")
    assert report_unknown.missing_vars == ("dolp_max", "result.detected_count")

    # Empty rules -> INCONCLUSIVE
    assert evaluate_compliance([], {}, vocab=vocab).verdict is ComplianceVerdict.INCONCLUSIVE

    # One true, one unknown -> INCONCLUSIVE
    report_partial = evaluate_compliance(rules, {"dolp_max": 0.02}, vocab=vocab)
    assert report_partial.verdict is ComplianceVerdict.INCONCLUSIVE

    # One false, one unknown -> FAIL
    report_fail = evaluate_compliance(rules, {"dolp_max": 0.25}, vocab=vocab)
    assert report_fail.verdict is ComplianceVerdict.FAIL
    assert report_fail.failed_rule_ids == ("RUL-000001",)

    # One error -> FAIL
    bad_rule = RuleSpec(
        entity_id="RUL-000099",
        version="1.0.0",
        scope=RuleScope.COMPLIANCE,
        predicate={"op": "eq", "var": "undeclared_metric", "value": 1},
        on_true="ok",
        on_false="fail",
        on_unknown=OnUnknownPolicy.BLOCK,
    )
    report_err = evaluate_compliance([bad_rule], {}, vocab=vocab)
    assert report_err.verdict is ComplianceVerdict.FAIL
    assert report_err.error_rule_ids == ("RUL-000099",)

    # All true -> PASS
    report_pass = evaluate_compliance(
        rules, {"dolp_max": 0.02, "result": {"detected_count": 24}}, vocab=vocab
    )
    assert report_pass.verdict is ComplianceVerdict.PASS


@pytest.mark.parametrize("scope", [RuleScope.SAFETY, RuleScope.COMPLIANCE])
@pytest.mark.parametrize("bad_policy", [OnUnknownPolicy.WARN, OnUnknownPolicy.IGNORE])
def test_fail_closed_scopes_reject_permissive_on_unknown(
    scope: RuleScope, bad_policy: OnUnknownPolicy
) -> None:
    with pytest.raises(ValueError, match="Fail-closed"):
        RuleSpec(
            entity_id="RUL-000010",
            version="1.0.0",
            scope=scope,
            predicate={"op": "eq", "var": "raw_loaded", "value": True},
            on_true="proceed",
            on_false="abort",
            on_unknown=bad_policy,
        )


def test_rule_outcomes_for_all_on_unknown_policies() -> None:
    vocab = _sample_vocab()
    pred = {"op": "eq", "var": "raw_loaded", "value": True}

    r_block = RuleSpec("R1", "1", RuleScope.PRECONDITION, pred, "ok", "no", OnUnknownPolicy.BLOCK)
    ev_block = evaluate_rule(r_block, {}, vocab=vocab)
    assert ev_block.outcome is RuleOutcome.BLOCKED
    assert ev_block.blocking is True
    assert ev_block.needs_input is False

    r_ask = RuleSpec("R2", "1", RuleScope.SAFETY, pred, "ok", "no", OnUnknownPolicy.ASK)
    ev_ask = evaluate_rule(r_ask, {}, vocab=vocab)
    assert ev_ask.outcome is RuleOutcome.ASK
    assert ev_ask.blocking is True
    assert ev_ask.needs_input is True

    r_warn = RuleSpec("R3", "1", RuleScope.INTERPRETATION, pred, "ok", "no", OnUnknownPolicy.WARN)
    ev_warn = evaluate_rule(r_warn, {}, vocab=vocab)
    assert ev_warn.outcome is RuleOutcome.WARN
    assert ev_warn.blocking is False

    r_ign = RuleSpec("R4", "1", RuleScope.APPLICABILITY, pred, "ok", "no", OnUnknownPolicy.IGNORE)
    ev_ign = evaluate_rule(r_ign, {}, vocab=vocab)
    assert ev_ign.outcome is RuleOutcome.IGNORED
    assert ev_ign.blocking is False


def test_between_exists_count_all_any() -> None:
    vocab = _sample_vocab()

    # between inclusive vs exclusive
    b_inc = {"op": "between", "var": "dolp_max", "min": 0.0, "max": 0.1}
    b_exc = {"op": "between", "var": "dolp_max", "min": 0.0, "max": 0.1, "inclusive": False}
    assert evaluate_predicate(b_inc, {"dolp_max": 0.1}, vocab=vocab).truth is TruthValue.TRUE
    assert evaluate_predicate(b_exc, {"dolp_max": 0.1}, vocab=vocab).truth is TruthValue.FALSE

    # exists: missing -> UNKNOWN, None -> FALSE, empty string/path -> FALSE, non-empty -> TRUE
    ex = {"op": "exists", "var": "dark_frame_path"}
    assert evaluate_predicate(ex, {}, vocab=vocab).truth is TruthValue.UNKNOWN
    assert evaluate_predicate(ex, {"dark_frame_path": None}, vocab=vocab).truth is TruthValue.FALSE
    assert evaluate_predicate(ex, {"dark_frame_path": ""}, vocab=vocab).truth is TruthValue.FALSE
    assert evaluate_predicate(ex, {"dark_frame_path": "/data/dark.dng"}, vocab=vocab).truth is TruthValue.TRUE

    # all / any / count with where (including unknown elements)
    p_all = {
        "op": "all",
        "var": "captures",
        "predicate": {"op": "lt", "var": "captures.clipped_ratio", "value": 0.05},
    }
    p_any = {
        "op": "any",
        "var": "captures",
        "predicate": {"op": "ge", "var": "captures.clipped_ratio", "value": 0.05},
    }
    p_cnt = {
        "op": "count",
        "var": "captures",
        "min": 2,
        "where": {"op": "lt", "var": "captures.clipped_ratio", "value": 0.05},
    }

    facts_good = {"captures": [{"clipped_ratio": 0.01}, {"clipped_ratio": 0.02}]}
    assert evaluate_predicate(p_all, facts_good, vocab=vocab).truth is TruthValue.TRUE
    assert evaluate_predicate(p_any, facts_good, vocab=vocab).truth is TruthValue.FALSE
    assert evaluate_predicate(p_cnt, facts_good, vocab=vocab).truth is TruthValue.TRUE

    # 2 valid + 1 unknown -> count min=2 is ALREADY guaranteed TRUE!
    facts_2_and_unknown = {
        "captures": [{"clipped_ratio": 0.01}, {"clipped_ratio": 0.02}, {}]
    }
    assert evaluate_predicate(p_cnt, facts_2_and_unknown, vocab=vocab).truth is TruthValue.TRUE
    assert evaluate_predicate(p_all, facts_2_and_unknown, vocab=vocab).truth is TruthValue.UNKNOWN

    # 1 valid + 1 unknown -> count min=2 is UNKNOWN (straddles boundary [1, 2])
    facts_1_and_unknown = {"captures": [{"clipped_ratio": 0.01}, {}]}
    assert evaluate_predicate(p_cnt, facts_1_and_unknown, vocab=vocab).truth is TruthValue.UNKNOWN
