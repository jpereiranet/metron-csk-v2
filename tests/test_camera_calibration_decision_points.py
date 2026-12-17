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
    ("DIA-900012", EXPORT, export(camera_name_constructed=True), True),
    ("DIA-900012", EXPORT, export(camera_name_constructed=False), False),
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
    ("DIA-900012", EXPORT, "provide", export(camera_name_constructed=True), "stop", {}),
    ("DIA-900012", EXPORT, "as_is", export(camera_name_constructed=True), "proceed", {}),
]


@pytest.mark.parametrize(("point", "action", "option", "facts", "verdict", "arguments"), ANSWERS)
def test_what_each_answer_does(
    point: str, action: str, option: str, facts: dict[str, Any], verdict: str, arguments: dict[str, Any]
) -> None:
    out = run(point, action, facts, resolutions={point: option})
    assert (out["verdict"], out["arguments"]) == (verdict, arguments), out


@pytest.mark.parametrize(
    "entity_id", ["DIA-900004", "DIA-900005", "DIA-900008", "DIA-900009", "DIA-900012"]
)
def test_decisions_reserved_for_the_user_are_asked_even_in_autonomous_mode(entity_id: str) -> None:
    point, action, facts, _ = next(c for c in CASES if c[0] == entity_id and c[3])
    assert run(point, action, facts, autonomous=True)["verdict"] == "ask"
