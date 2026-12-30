"""The published decision points of camera_calibration: when each one asks, and what each answer does."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from metron_csk.logic import StateVar, StateVocabulary, ValueType
from metron_csk.logic.deliberation import DecisionPoint, deliberate, validate_deliberation

KNOWLEDGE = Path(__file__).resolve().parents[1] / "knowledge"
DOCS = {
    doc["id"]: doc
    for path in sorted((KNOWLEDGE / "deliberation").glob("*.yaml"))
    for doc in [yaml.safe_load(path.read_text(encoding="utf-8"))]
}
# Files without a ``deliberation`` block are knowledge only.
DOCS = {i: d for i, d in DOCS.items() if "deliberation" in d}
POINTS = [DecisionPoint(i, d["label"], d["deliberation"]) for i, d in DOCS.items()]
_vars = yaml.safe_load((KNOWLEDGE / "vocabularies" / "camera_calibration.findings.yaml").read_text("utf-8"))
VOCAB = StateVocabulary([StateVar(v["var_name"], ValueType(v["value_type"])) for v in _vars["variables"]])

PREPARE, SAMPLE = "prepare_stage_05_06_dataset", "run_stage_04_sampling"
FIT, EXPORT = "fit_and_compare_stage_07_models", "export_stage_09_profile"


def request(action: str, **values: Any) -> dict[str, Any]:
    return {f"finding.request.{action}.{k}": v for k, v in values.items()}


def run(point: str, action: str, facts: dict[str, Any], **kw: Any) -> Any:
    chosen = [p for p in POINTS if p.entity_id == point]
    return deliberate(chosen, action=action, facts=facts, vocab=VOCAB, **kw)


@pytest.mark.parametrize("entity_id", sorted(DOCS))
def test_every_point_is_publishable(entity_id: str) -> None:
    assert validate_deliberation(DOCS[entity_id]["deliberation"], VOCAB) == []


OVERFIT = {"overfitting_ratio": 2.4, "cv_minus_train_delta_e00": 1.3, "simpler_model_available": True}
SOUND = {"overfitting_ratio": 1.2, "cv_minus_train_delta_e00": 0.2, "simpler_model_available": True}


def export(**changes: Any) -> dict[str, Any]:
    base = {
        "requires_approximation": True,
        "exact_model_available": True,
        "selected_is_exact": False,
        "p_value_vs_exact_model": 0.01,
        "camera_name_constructed": False,
        "exposure_change_delta_e00": 0.0,
        "proportional_model_available": True,
        "profile_approximation_error_delta_e00": 0.0,
        **SOUND,
    }
    return request(EXPORT, **{**base, **changes})


CASES = [
    ("DIA-900003", PREPARE, request(PREPARE, sequence_cause="SCAN_ORDER_OR_ORIENTATION_MISMATCH"), True),
    ("DIA-900003", PREPARE, request(PREPARE, sequence_cause="COHERENT"), False),
    ("DIA-900004", PREPARE, request(PREPARE, sequence_cause="CHART_REF_OR_ENCODING_MISMATCH"), True),
    ("DIA-900004", PREPARE, request(PREPARE, sequence_cause="COHERENT"), False),
    ("DIA-900005", PREPARE, request(PREPARE, green_asymmetry_pct=2.01), True),
    ("DIA-900005", PREPARE, request(PREPARE, green_asymmetry_pct=2.0), False),
    ("DIA-900006", PREPARE, request(PREPARE, min_pixels_per_patch=63), True),
    ("DIA-900006", PREPARE, request(PREPARE, min_pixels_per_patch=64), False),
    ("DIA-900007", FIT, request(FIT, gram_condition_number=10001.0), True),
    ("DIA-900007", FIT, request(FIT, gram_condition_number=10000.0), False),
    ("DIA-900008", SAMPLE, request(SAMPLE, iso=401.0), True),
    ("DIA-900008", SAMPLE, request(SAMPLE, iso=400.0), False),
    ("DIA-900008", SAMPLE, {}, False),
    ("DIA-900009", PREPARE, request(PREPARE, white_patch_clipped=True), True),
    ("DIA-900009", PREPARE, request(PREPARE, white_patch_clipped=False), False),
    ("DIA-900010", EXPORT, export(**OVERFIT), True),
    ("DIA-900010", EXPORT, export(**{**OVERFIT, "overfitting_ratio": 1.5}), False),
    ("DIA-900010", EXPORT, export(**{**OVERFIT, "cv_minus_train_delta_e00": 0.25}), False),
    ("DIA-900010", EXPORT, export(**{**OVERFIT, "simpler_model_available": False}), False),
    ("DIA-900011", EXPORT, export(p_value_vs_exact_model=0.24), True),
    ("DIA-900011", EXPORT, export(p_value_vs_exact_model=0.05), False),
    ("DIA-900011", EXPORT, export(p_value_vs_exact_model=-1.0), False),
    ("DIA-900011", EXPORT, export(p_value_vs_exact_model=0.24, selected_is_exact=True), False),
    ("DIA-900038", EXPORT, request(EXPORT, dual_neutral_order_doubtful=True, dual_high_fit_error=False), True),
    ("DIA-900038", EXPORT, request(EXPORT, dual_neutral_order_doubtful=False, dual_high_fit_error=True), True),
    ("DIA-900038", EXPORT, request(EXPORT, dual_neutral_order_doubtful=False, dual_high_fit_error=False), False),
    # A single-illuminant export says nothing about a pair.
    ("DIA-900038", EXPORT, export(), False),
    ("DIA-900033", EXPORT, export(profile_name_declared=False), True),
    ("DIA-900033", EXPORT, export(profile_name_declared=True), False),
]

CASES += [
    ("DIA-900013", PREPARE, request(PREPARE, capture_illuminant_declared=False), True),
    ("DIA-900013", PREPARE, request(PREPARE, capture_illuminant_declared=True), False),
    ("DIA-900014", EXPORT, request(EXPORT, output_exists=True), True),
    ("DIA-900014", EXPORT, request(EXPORT, output_exists=False), False),
    ("DIA-900015", EXPORT, request(EXPORT, best_model_cv_delta_e00=3.01), True),
    ("DIA-900015", EXPORT, request(EXPORT, best_model_cv_delta_e00=3.0), False),
    ("DIA-900015", EXPORT, {}, False),
    ("DIA-900016", PREPARE, request(PREPARE, white_patch_clipped=False, clipped_colour_patch_count=1), True),
    ("DIA-900016", PREPARE, request(PREPARE, white_patch_clipped=False, clipped_colour_patch_count=0), False),
    # With the white clipped as well, DIA-900009 already asks for the same retake.
    ("DIA-900016", PREPARE, request(PREPARE, white_patch_clipped=True, clipped_colour_patch_count=3), False),
    ("DIA-900017", PREPARE, request(PREPARE, white_patch_level_pct=39.9), True),
    ("DIA-900017", PREPARE, request(PREPARE, white_patch_level_pct=40.0), False),
    ("DIA-900018", PREPARE, request(PREPARE, patch_variation_pct=8.1), True),
    ("DIA-900018", PREPARE, request(PREPARE, patch_variation_pct=8.0), False),
    ("DIA-900019", EXPORT, request(EXPORT, worst_patch_delta_e00=9.4, worst_to_median_ratio=5.9), True),
    ("DIA-900019", EXPORT, request(EXPORT, worst_patch_delta_e00=6.0, worst_to_median_ratio=5.9), False),
    ("DIA-900019", EXPORT, request(EXPORT, worst_patch_delta_e00=9.4, worst_to_median_ratio=3.0), False),
    ("DIA-900019", EXPORT, {}, False),
    ("DIA-900020", EXPORT, request(EXPORT, tone_curve_active=True), True),
    ("DIA-900020", EXPORT, request(EXPORT, tone_curve_active=False), False),
]


@pytest.mark.parametrize(("point", "action", "facts", "asks"), CASES)
def test_when_each_point_asks(point: str, action: str, facts: dict[str, Any], asks: bool) -> None:
    out = run(point, action, facts)
    assert out["verdict"] == ("ask" if asks else "proceed"), out


@pytest.mark.parametrize("overfit", [OVERFIT, SOUND], ids=["overfitted", "sound"])
@pytest.mark.parametrize("p_value", [-1.0, 0.01, 0.05, 0.051, 0.24, 1.0])
def test_at_most_one_question_about_which_model_to_export(overfit: dict[str, Any], p_value: float) -> None:
    out = deliberate(
        POINTS, action=EXPORT, facts=export(**overfit, p_value_vs_exact_model=p_value), vocab=VOCAB
    )
    asked = [d["decision_id"] for d in out["decisions"]]
    if overfit is OVERFIT:
        assert asked == ["DIA-900010"]
    else:
        assert asked == ["DIA-900011" if p_value > 0.05 else "DIA-900002"]


ANSWERS = [
    (
        "DIA-900003", PREPARE, "reorder",
        request(
            PREPARE, sequence_cause="SCAN_ORDER_OR_ORIENTATION_MISMATCH", suggested_scan_order="reversed"
        ),
        "proceed", {"scan_order": "reversed"},
    ),
    (
        "DIA-900003", PREPARE, "replace_chart",
        request(PREPARE, sequence_cause="SCAN_ORDER_OR_ORIENTATION_MISMATCH"), "stop", {},
    ),
    (
        "DIA-900004", PREPARE, "other_reference",
        request(PREPARE, sequence_cause="CHART_REF_OR_ENCODING_MISMATCH"), "stop", {},
    ),
    ("DIA-900005", PREPARE, "continue", request(PREPARE, green_asymmetry_pct=3.4), "proceed", {}),
    (
        "DIA-900006", PREPARE, "enlarge",
        request(PREPARE, min_pixels_per_patch=41, suggested_sampling_fraction=0.69),
        "proceed", {"sampling_fraction": 0.69},
    ),
    (
        "DIA-900007", FIT, "regularise", request(FIT, gram_condition_number=5e4), "proceed",
        {"model_names": ["linear_ccm", "white_preserving_ccm", "regularized_ccm", "rpcc2"]},
    ),
    ("DIA-900008", SAMPLE, "retake", request(SAMPLE, iso=3200.0), "stop", {}),
    ("DIA-900008", SAMPLE, "robust", request(SAMPLE, iso=3200.0), "proceed", {"estimator": "trimmed_mean"}),
    ("DIA-900009", PREPARE, "retake", request(PREPARE, white_patch_clipped=True), "stop", {}),
    (
        "DIA-900010", EXPORT, "simpler", export(**OVERFIT, simpler_model="linear_ccm"),
        "proceed", {"model_name": "linear_ccm", "include_huesatmap": False},
    ),
    (
        "DIA-900011", EXPORT, "exact", export(p_value_vs_exact_model=0.24, exact_model="linear_ccm"),
        "proceed", {"model_name": "linear_ccm", "include_huesatmap": False},
    ),
    ("DIA-900011", EXPORT, "selected", export(p_value_vs_exact_model=0.24), "proceed", {}),
    ("DIA-900033", EXPORT, "type", export(profile_name_declared=False), "stop", {}),
    (
        "DIA-900033", EXPORT, "proposed",
        export(profile_name_declared=False, proposed_profile_name="Nikon D90 D75 2026-12-18"),
        "proceed", {"profile_name": "Nikon D90 D75 2026-12-18"},
    ),
]

ANSWERS += [
    ("DIA-900013", PREPARE, "declare", request(PREPARE, capture_illuminant_declared=False), "stop", {}),
    ("DIA-900013", PREPARE, "assume", request(PREPARE, capture_illuminant_declared=False), "proceed", {}),
    ("DIA-900014", EXPORT, "rename", request(EXPORT, output_exists=True), "proceed", {"if_exists": "rename"}),
    ("DIA-900014", EXPORT, "overwrite", request(EXPORT, output_exists=True), "proceed", {}),
    ("DIA-900015", EXPORT, "review", request(EXPORT, best_model_cv_delta_e00=4.8), "stop", {}),
    (
        "DIA-900016", PREPARE, "retake",
        request(PREPARE, white_patch_clipped=False, clipped_colour_patch_count=1), "stop", {},
    ),
    ("DIA-900017", PREPARE, "retake", request(PREPARE, white_patch_level_pct=30.0), "stop", {}),
    ("DIA-900018", PREPARE, "check", request(PREPARE, patch_variation_pct=14.0), "stop", {}),
    (
        "DIA-900019", EXPORT, "review",
        request(EXPORT, worst_patch_delta_e00=9.4, worst_to_median_ratio=5.9), "stop", {},
    ),
    (
        "DIA-900020", EXPORT, "linear", request(EXPORT, tone_curve_active=True),
        "proceed", {"linear_tone_curve": True},
    ),
    ("DIA-900020", EXPORT, "keep", request(EXPORT, tone_curve_active=True), "proceed", {}),
]


@pytest.mark.parametrize(("point", "action", "option", "facts", "verdict", "arguments"), ANSWERS)
def test_what_each_answer_does(
    point: str, action: str, option: str, facts: dict[str, Any], verdict: str, arguments: dict[str, Any]
) -> None:
    out = run(point, action, facts, resolutions={point: option})
    assert (out["verdict"], out["arguments"]) == (verdict, arguments), out


@pytest.mark.parametrize(
    "entity_id",
    [
        "DIA-900004", "DIA-900005", "DIA-900008", "DIA-900009", "DIA-900013", "DIA-900033",
        "DIA-900015", "DIA-900016", "DIA-900017", "DIA-900018", "DIA-900019",
    ],
)
def test_decisions_reserved_for_the_user_are_asked_even_in_autonomous_mode(entity_id: str) -> None:
    point, action, facts, _ = next(c for c in CASES if c[0] == entity_id and c[3])
    assert run(point, action, facts, autonomous=True)["verdict"] == "ask"


VFF = "finding.run_stage_05_uniformity.uniformity.virtual_flatfield."
GRADIENT_POINTS = [p for p in POINTS if p.entity_id in {"DIA-000003", "DIA-900021", "DIA-900022", "DIA-900048"}]


def gradient(status: str, recommended: bool, linear: bool = True, veil: str = "NO_EVIDENCE") -> dict[str, Any]:
    return {
        **request(
            PREPARE,
            nonuniformity_status=status,
            nonuniformity_correction_recommended=recommended,
            veil_status=veil,
        ),
        VFF + "diagnosis.status": status,
        VFF + "diagnosis.correction_recommended": recommended,
        VFF + "scene_linear": linear,
    }


@pytest.mark.parametrize(
    ("facts", "asked"),
    [
        (gradient("LIKELY_NONUNIFORMITY", True), ["DIA-000003"]),
        (gradient("LIKELY_NONUNIFORMITY", False), ["DIA-900021"]),
        (gradient("LIKELY_NONUNIFORMITY", False, linear=False), ["DIA-900021"]),
        (gradient("POSSIBLE_NONUNIFORMITY", False), ["DIA-900048"]),
        (gradient("INCONCLUSIVE", False), ["DIA-900022"]),
        (gradient("INCONCLUSIVE", False, linear=False), []),
        (gradient("NO_EVIDENCE", False), []),
        (gradient("INSUFFICIENT_DATA", False), []),
        (gradient("LIKELY_NONUNIFORMITY", True, veil="INSUFFICIENT_DATA"), ["DIA-000003"]),
        (gradient("LIKELY_NONUNIFORMITY", True, veil="LIKELY_VEIL"), []),
        (gradient("LIKELY_NONUNIFORMITY", True, veil="POSSIBLE_VEIL"), []),
    ],
)
def test_which_gradient_question_is_asked(facts: dict[str, Any], asked: list[str]) -> None:
    out = deliberate(GRADIENT_POINTS, action=PREPARE, facts=facts, vocab=VOCAB)
    assert [d["decision_id"] for d in out.get("decisions") or []] == asked, out


FORCED = {
    "virtual_flatfield_action": "compensate_patch_samples",
    "force_virtual_flatfield_compensation": True,
}


@pytest.mark.parametrize(
    ("point", "facts", "option", "verdict", "arguments"),
    [
        ("DIA-000003", gradient("LIKELY_NONUNIFORMITY", True), "compensate", "proceed",
         {"virtual_flatfield_action": "compensate_patch_samples"}),
        ("DIA-000003", gradient("LIKELY_NONUNIFORMITY", True), "weights", "proceed",
         {"virtual_flatfield_action": "inject_spatial_weights"}),
        ("DIA-000003", gradient("LIKELY_NONUNIFORMITY", True), "keep", "proceed",
         {"virtual_flatfield_action": "diagnostic_only"}),
        ("DIA-000003", gradient("LIKELY_NONUNIFORMITY", True), "retake", "stop", {}),
        ("DIA-900021", gradient("LIKELY_NONUNIFORMITY", False), "weights", "proceed",
         {"virtual_flatfield_action": "inject_spatial_weights"}),
        ("DIA-900021", gradient("LIKELY_NONUNIFORMITY", False), "force", "proceed", FORCED),
        ("DIA-900048", gradient("POSSIBLE_NONUNIFORMITY", False), "force", "proceed", FORCED),
        ("DIA-900048", gradient("POSSIBLE_NONUNIFORMITY", False), "retake", "stop", {}),
    ],
)
def test_what_each_gradient_answer_does(
    point: str, facts: dict[str, Any], option: str, verdict: str, arguments: dict[str, Any]
) -> None:
    out = run(point, PREPARE, facts, resolutions={point: option})
    assert (out["verdict"], out["arguments"]) == (verdict, arguments), out


@pytest.mark.parametrize(
    ("point", "facts"),
    [
        ("DIA-900021", gradient("LIKELY_NONUNIFORMITY", False)),
        ("DIA-900022", gradient("INCONCLUSIVE", False)),
    ],
)
def test_an_agent_never_decides_alone_on_a_gradient_the_application_distrusts(
    point: str, facts: dict[str, Any]
) -> None:
    assert run(point, PREPARE, facts, autonomous=True)["verdict"] == "ask"


@pytest.mark.parametrize(
    ("point", "action", "facts", "arguments"),
    [
        ("DIA-900043", PREPARE, request(PREPARE, black_offset_pct=-1.5), {}),
        ("DIA-900044", PREPARE, request(PREPARE, veil_status="LIKELY_VEIL", veil_can_be_subtracted=True), {}),
        ("DIA-900045", PREPARE, request(PREPARE, veil_status="LIKELY_VEIL", veil_can_be_subtracted=False), {}),
        ("DIA-900046", PREPARE, request(PREPARE, white_spread_pct=15.5), {}),
        ("DIA-900047", "configure_stage_08b_tone_curve", request("configure_stage_08b_tone_curve", neutral_step_plateau=True, neutral_correction_requested=True), {}),
    ],
)
def test_capture_defect_questions_are_left_to_the_user(
    point: str, action: str, facts: dict[str, Any], arguments: dict[str, Any]
) -> None:
    assert run(point, action, facts, autonomous=True)["verdict"] == "ask"
    assert run(point, action, {})["verdict"] == "proceed"


# --- how the values of a TIFF are encoded -------------------------------------------------------------

TIFF_PROFILES = {
    "DIA-900023": ("AdobeRGB", {"transfer_function": "GAMMA", "gamma": 2.19921875}),
    "DIA-900024": ("sRGB", {"transfer_function": "SRGB"}),
    "DIA-900025": ("ProPhotoRGB", {"transfer_function": "GAMMA", "gamma": 1.8}),
    "DIA-900026": ("", None),
}


def tiff(profile: str, declared: bool = False) -> dict[str, Any]:
    return request(
        PREPARE, tiff_encoding_declared=declared, tiff_profile_encoding=profile, tiff_bit_depth=8
    )


@pytest.mark.parametrize("point", list(TIFF_PROFILES))
def test_the_tiff_question_matching_its_profile_is_the_only_one_asked(point: str) -> None:
    for owner, (profile, _) in TIFF_PROFILES.items():
        asked = run(owner, PREPARE, tiff(profile))["verdict"] != "proceed"
        assert asked, owner
        other = run(point, PREPARE, tiff(profile))["verdict"] != "proceed"
        assert other == (owner == point), (point, owner)


@pytest.mark.parametrize("point", list(TIFF_PROFILES))
def test_a_declared_tiff_or_a_raw_capture_is_not_asked_about(point: str) -> None:
    profile = TIFF_PROFILES[point][0]
    assert run(point, PREPARE, tiff(profile, declared=True))["verdict"] == "proceed"
    assert run(point, PREPARE, request(PREPARE, white_patch_level_pct=80.0))["verdict"] == "proceed"


@pytest.mark.parametrize("point", list(TIFF_PROFILES))
def test_the_encoding_of_a_tiff_is_always_the_users_call(point: str) -> None:
    facts = tiff(TIFF_PROFILES[point][0])
    assert run(point, PREPARE, facts, autonomous=True)["verdict"] == "ask"


@pytest.mark.parametrize(("point", "profile_args"), [(p, v[1]) for p, v in TIFF_PROFILES.items() if v[1]])
def test_the_curve_of_the_profile_is_what_gets_declared(point: str, profile_args: dict[str, Any]) -> None:
    facts = tiff(TIFF_PROFILES[point][0])
    out = run(point, PREPARE, facts, resolutions={point: "profile"})
    assert (out["verdict"], out["arguments"]) == ("proceed", profile_args)


@pytest.mark.parametrize(
    ("option", "arguments"),
    [
        ("srgb", {"transfer_function": "SRGB"}),
        ("gamma22", {"transfer_function": "GAMMA", "gamma": 2.2}),
        ("linear", {"transfer_function": "LINEAR"}),
    ],
)
def test_without_a_profile_the_user_names_the_encoding(option: str, arguments: dict[str, Any]) -> None:
    out = run("DIA-900026", PREPARE, tiff(""), resolutions={"DIA-900026": option})
    assert (out["verdict"], out["arguments"]) == ("proceed", arguments)


@pytest.mark.parametrize("point", list(TIFF_PROFILES))
def test_stopping_leaves_the_encoding_to_the_user(point: str) -> None:
    out = run(point, PREPARE, tiff(TIFF_PROFILES[point][0]), resolutions={point: "stop"})
    assert (out["verdict"], out["arguments"]) == ("stop", {})


# --- declared illuminant against the light the camera measured ----------------------------------------


def light(mired: float, declared: bool = True) -> dict[str, Any]:
    return request(
        PREPARE,
        capture_illuminant_declared=declared,
        capture_illuminant="D65",
        capture_illuminant_cct_k=6504.0,
        light_estimate_cct_k=3000.0,
        illuminant_mismatch_mired=mired,
    )


@pytest.mark.parametrize(
    ("mired", "declared", "asks"),
    [
        (80.1, True, True),
        (80.0, True, False),
        (24.3, True, False),
        (172.1, True, True),
        (172.1, False, False),
    ],
)
def test_a_declared_illuminant_is_questioned_only_when_far_from_the_measured_light(
    mired: float, declared: bool, asks: bool
) -> None:
    assert (run("DIA-900027", PREPARE, light(mired, declared))["verdict"] != "proceed") is asks


def test_nothing_is_asked_when_the_camera_gave_no_light_estimate() -> None:
    facts = request(PREPARE, capture_illuminant_declared=True, capture_illuminant="D65")
    assert run("DIA-900027", PREPARE, facts)["verdict"] == "proceed"


def test_the_illuminant_is_always_the_users_call() -> None:
    assert run("DIA-900027", PREPARE, light(172.0), autonomous=True)["verdict"] == "ask"


@pytest.mark.parametrize(("option", "verdict"), [("check", "stop"), ("keep", "proceed")])
def test_what_each_answer_about_the_light_does(option: str, verdict: str) -> None:
    out = run("DIA-900027", PREPARE, light(172.0), resolutions={"DIA-900027": option})
    assert (out["verdict"], out["arguments"]) == (verdict, {})


def test_the_undeclared_illuminant_question_shows_both_estimates() -> None:
    facts = request(
        PREPARE,
        capture_illuminant_declared=False,
        capture_illuminant="D65",
        light_estimate_cct_k=7123.0,
        light_estimate_source="grey_patches",
        camera_white_balance_cct_k=4907.0,
        illuminant_mismatch_mired=13.4,
    )
    out = run("DIA-900013", PREPARE, facts)
    shown = {c["label"]: c["value"] for c in out["decisions"][0]["context"]}
    assert shown["Estimated colour temperature of the light (K)"] == 7123.0
    assert shown["Colour temperature of the camera white balance (K)"] == 4907.0


# --- a model that does not keep its colours with the exposure -----------------------------------------

SHIFTING = {"exposure_change_delta_e00": 2.73, "proportional_model_available": True}


def shifting(**changes: Any) -> dict[str, Any]:
    return export(**{**SHIFTING, **changes})


@pytest.mark.parametrize(
    ("facts", "asks"),
    [
        (shifting(), True),
        (shifting(exposure_change_delta_e00=1.01), True),
        (shifting(exposure_change_delta_e00=1.0), False),
        (shifting(exposure_change_delta_e00=0.0), False),
        (shifting(proportional_model_available=False), False),
        (shifting(**OVERFIT), False),  # the overfitting question comes first
    ],
)
def test_when_the_exposure_question_is_asked(facts: dict[str, Any], asks: bool) -> None:
    assert (run("DIA-900028", EXPORT, facts)["verdict"] == "ask") is asks


@pytest.mark.parametrize("p_value", [-1.0, 0.01, 0.05, 0.051, 0.24, 1.0])
@pytest.mark.parametrize("overfit", [OVERFIT, SOUND], ids=["overfitted", "sound"])
@pytest.mark.parametrize("shift", [0.0, 2.73], ids=["proportional", "not_proportional"])
def test_one_question_about_the_model_whatever_the_reason(
    shift: float, overfit: dict[str, Any], p_value: float
) -> None:
    facts = export(**overfit, p_value_vs_exact_model=p_value, exposure_change_delta_e00=shift)
    decided = deliberate(POINTS, action=EXPORT, facts=facts, vocab=VOCAB)
    asked = [d["decision_id"] for d in decided["decisions"]]
    assert len(asked) == 1, asked
    if overfit is OVERFIT:
        assert asked == ["DIA-900010"]
    elif shift > 1.0:
        assert asked == ["DIA-900028"]


def test_the_exposure_of_the_profile_is_always_the_users_call() -> None:
    assert run("DIA-900028", EXPORT, shifting(), autonomous=True)["verdict"] == "ask"


@pytest.mark.parametrize(
    ("option", "arguments"),
    [
        ("proportional", {"model_name": "als_dct", "include_huesatmap": False}),
        ("selected", {}),
    ],
)
def test_what_each_exposure_answer_does(option: str, arguments: dict[str, Any]) -> None:
    facts = shifting(proportional_model="als_dct", proportional_model_cv_delta_e00=2.62)
    out = run("DIA-900028", EXPORT, facts, resolutions={"DIA-900028": option})
    assert (out["verdict"], out["arguments"]) == ("proceed", arguments)


# --- a model that does not keep its colours with the exposure and has no substitute ---------------------

ALL_REASONS = [
    {"overfit": o, "p": p, "approx": a, "exact": e, "is_exact": i, "alt": t, "shift": s, "err": r}
    for o in ("overfit", "sound")
    for p in (-1.0, 0.01, 0.24)
    for a in (True, False)
    for e in (True, False)
    for i in (True, False)
    for t in (True, False)
    for s in (0.0, 2.73)
    for r in (0.0, 0.91)
]


def _everything(case: dict[str, Any]) -> list[str]:
    facts = export(
        **(OVERFIT if case["overfit"] == "overfit" else SOUND),
        p_value_vs_exact_model=case["p"],
        requires_approximation=case["approx"],
        exact_model_available=case["exact"],
        selected_is_exact=case["is_exact"],
        proportional_model_available=case["alt"],
        proportional_model="als_dct" if case["alt"] else "",
        exposure_change_delta_e00=case["shift"],
        profile_approximation_error_delta_e00=case["err"],
    )
    decided = deliberate(POINTS, action=EXPORT, facts=facts, vocab=VOCAB)
    return [d["decision_id"] for d in decided["decisions"]]


@pytest.mark.parametrize("case", ALL_REASONS, ids=lambda c: "-".join(str(v) for v in c.values()))
def test_never_two_questions_about_which_model_to_export(case: dict[str, Any]) -> None:
    assert len(_everything(case)) <= 1


def test_a_shifting_model_without_substitute_is_never_left_unasked_when_nothing_else_asks() -> None:
    silent = [
        c for c in ALL_REASONS
        if c["shift"] > 1.0 and not c["alt"] and not _everything({**c, "shift": 0.0})
    ]
    assert silent
    assert all(_everything(c) == ["DIA-900029"] for c in silent)


def test_the_substitute_question_wins_over_the_one_without_substitute() -> None:
    case = {"overfit": "sound", "p": 0.24, "approx": True, "exact": True, "is_exact": False,
            "alt": True, "shift": 2.73, "err": 0.0}
    assert _everything(case) == ["DIA-900028"]
    assert _everything({**case, "alt": False}) == ["DIA-900011"]


@pytest.mark.parametrize("shift", [1.01, 1.0, 0.0])
def test_the_threshold_of_the_question_without_substitute(shift: float) -> None:
    facts = export(
        exposure_change_delta_e00=shift,
        proportional_model_available=False,
        exact_model_available=False,
        requires_approximation=False,
    )
    assert (run("DIA-900029", EXPORT, facts)["verdict"] == "ask") is (shift > 1.0)


@pytest.mark.parametrize(("option", "verdict"), [("fit", "stop"), ("selected", "proceed")])
def test_what_each_answer_without_substitute_does(option: str, verdict: str) -> None:
    facts = export(
        exposure_change_delta_e00=2.73,
        proportional_model_available=False,
        exact_model_available=False,
        requires_approximation=False,
    )
    out = run("DIA-900029", EXPORT, facts, resolutions={"DIA-900029": option})
    assert (out["verdict"], out["arguments"]) == (verdict, {})
    assert run("DIA-900029", EXPORT, facts, autonomous=True)["verdict"] == "ask"


# --- the correction of the exposure or the curve with the neutral patches ------------------------------

TONE = "configure_stage_08b_tone_curve"


def tone_correction(**changes: Any) -> dict[str, Any]:
    facts: dict[str, Any] = {
        "neutral_correction_requested": True,
        "colour_error_before_delta_e00": 2.85,
        "colour_error_after_delta_e00": 4.29,
        "colour_error_increase_delta_e00": 1.44,
        "neutral_error_before_delta_e00": 2.61,
        "neutral_error_after_delta_e00": 0.78,
        "chromatic_error_before_delta_e00": 2.94,
        "chromatic_error_after_delta_e00": 5.46,
        "reference_model": "linear_ccm",
    }
    facts.update(changes)
    return request(TONE, **facts)


@pytest.mark.parametrize(
    ("changes", "asks"),
    [
        ({}, True),
        ({"colour_error_increase_delta_e00": 1.0}, False),
        ({"colour_error_increase_delta_e00": -0.4}, False),
        ({"neutral_correction_requested": False}, False),
    ],
)
def test_the_neutral_correction_is_questioned_only_when_the_colours_get_worse(
    changes: dict[str, Any], asks: bool
) -> None:
    assert (run("DIA-900031", TONE, tone_correction(**changes))["verdict"] == "ask") is asks


@pytest.mark.parametrize(
    ("option", "arguments"),
    [
        ("leave_out", {"estimate_ev_from_neutrals": False, "fit_empirical_from_neutrals": False}),
        ("apply", {}),
    ],
)
def test_what_each_neutral_correction_answer_does(option: str, arguments: dict[str, Any]) -> None:
    out = run("DIA-900031", TONE, tone_correction(), resolutions={"DIA-900031": option})
    assert (out["verdict"], out["arguments"]) == ("proceed", arguments)


def test_the_neutral_correction_question_is_never_delegated() -> None:
    assert run("DIA-900031", TONE, tone_correction(), autonomous=True)["verdict"] == "ask"


# --- a non-linear model whose profile is only an approximation, without a matrix model ----------------------


def approximated(**changes: Any) -> dict[str, Any]:
    base = {
        "requires_approximation": True,
        "exact_model_available": False,
        "profile_approximation_error_delta_e00": 0.91,
    }
    return export(**{**base, **changes})


@pytest.mark.parametrize(
    ("changes", "asks"),
    [
        ({}, True),
        ({"profile_approximation_error_delta_e00": 0.5}, False),
        ({"profile_approximation_error_delta_e00": 0.51}, True),
        ({"exact_model_available": True}, False),
        ({"requires_approximation": False}, False),
        ({"exposure_change_delta_e00": 2.0}, False),
        ({**OVERFIT}, False),
    ],
)
def test_the_approximated_profile_question(changes: dict[str, Any], asks: bool) -> None:
    assert (run("DIA-900032", EXPORT, approximated(**changes))["verdict"] == "ask") is asks


@pytest.mark.parametrize(
    ("option", "verdict", "arguments"),
    [("approximate", "proceed", {"include_huesatmap": True}), ("stop", "stop", {})],
)
def test_what_each_approximated_profile_answer_does(
    option: str, verdict: str, arguments: dict[str, Any]
) -> None:
    out = run("DIA-900032", EXPORT, approximated(), resolutions={"DIA-900032": option})
    assert (out["verdict"], out["arguments"]) == (verdict, arguments)


# --- the lens of the .cal -------------------------------------------------------------------------------

LENS_POINTS = [p for p in POINTS if p.entity_id in {f"DIA-9000{n}" for n in (39, 40, 41, 42)}]


def lens(**changes: Any) -> dict[str, Any]:
    base = {
        "lens_selected": True,
        "lens_cal_written": True,
        "lens_cal_can_be_added": False,
        "lens_views": 18,
        "lens_mismatch": False,
        "lens_not_for_raw": False,
    }
    return request(EXPORT, **{**base, **changes})


DCP_ONLY = {"lens_cal_written": False, "lens_cal_can_be_added": True}


@pytest.mark.parametrize(
    ("facts", "asked"),
    [
        (lens(), []),
        (lens(lens_mismatch=True), ["DIA-900039"]),
        (lens(lens_not_for_raw=True), ["DIA-900040"]),
        (lens(lens_views=9), ["DIA-900041"]),
        (lens(lens_views=10), []),
        # A lens file that does not say how many photographs it used.
        (lens(lens_views=0), []),
        (lens(lens_mismatch=True, lens_not_for_raw=True, lens_views=4), ["DIA-900039"]),
        (lens(lens_not_for_raw=True, lens_views=4), ["DIA-900040"]),
        (lens(**DCP_ONLY), ["DIA-900042"]),
        (lens(**DCP_ONLY, lens_mismatch=True), []),
        (lens(**DCP_ONLY, lens_not_for_raw=True), []),
        (lens(**DCP_ONLY, lens_selected=False, lens_views=0), []),
        (export(), []),
    ],
)
def test_which_lens_question_is_asked(facts: dict[str, Any], asked: list[str]) -> None:
    out = deliberate(LENS_POINTS, action=EXPORT, facts=facts, vocab=VOCAB)
    assert [d["decision_id"] for d in out.get("decisions") or []] == asked, out


@pytest.mark.parametrize(
    ("point", "facts", "option", "verdict", "arguments"),
    [
        ("DIA-900039", lens(lens_mismatch=True), "change", "stop", {}),
        ("DIA-900039", lens(lens_mismatch=True), "keep", "proceed", {}),
        ("DIA-900040", lens(lens_not_for_raw=True), "recalibrate", "stop", {}),
        ("DIA-900041", lens(lens_views=6), "retake", "stop", {}),
        ("DIA-900042", lens(**DCP_ONLY), "add_cal", "proceed", {"include_calibration_json": True}),
        ("DIA-900042", lens(**DCP_ONLY), "dcp_only", "proceed", {}),
    ],
)
def test_what_each_lens_answer_does(
    point: str, facts: dict[str, Any], option: str, verdict: str, arguments: dict[str, Any]
) -> None:
    out = run(point, EXPORT, facts, resolutions={point: option})
    assert (out["verdict"], out["arguments"]) == (verdict, arguments), out
