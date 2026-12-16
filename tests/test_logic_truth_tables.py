"""Exhaustive four-valued Kleene truth tables and JSON Schema checks (M1)."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from metron_csk.logic import (
    ALLOWED_OPERATORS,
    TruthValue,
    evaluate_predicate,
    kleene_and,
    kleene_implies,
    kleene_not,
    kleene_or,
    validate_predicate_structure,
)

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "predicate.schema.json"
PREDICATE_SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
SCHEMA_VALIDATOR = jsonschema.Draft202012Validator(PREDICATE_SCHEMA)

T, F, U, E = TruthValue.TRUE, TruthValue.FALSE, TruthValue.UNKNOWN, TruthValue.ERROR

# Map each TruthValue to a predicate + facts yielding that exact value.
ATOM_FOR_TRUTH: dict[TruthValue, tuple[dict[str, object], dict[str, object]]] = {
    T: ({"op": "eq", "var": "t_var", "value": 1}, {"t_var": 1}),
    F: ({"op": "eq", "var": "f_var", "value": 1}, {"f_var": 0}),
    U: ({"op": "eq", "var": "u_var", "value": 1}, {}),
    E: ({"op": "lt", "var": "e_var", "value": 1}, {"e_var": "not_a_number"}),
}


@pytest.mark.parametrize(
    ("inp", "expected"),
    [
        (T, F),
        (F, T),
        (U, U),
        (E, E),
    ],
)
def test_kleene_not_truth_table(inp: TruthValue, expected: TruthValue) -> None:
    assert kleene_not(inp) is expected
    pred, facts = ATOM_FOR_TRUTH[inp]
    assert evaluate_predicate({"op": "not", "arg": pred}, facts).truth is expected


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        (T, T, T),
        (T, F, F),
        (T, U, U),
        (T, E, E),
        (F, T, F),
        (F, F, F),
        (F, U, F),
        (F, E, E),
        (U, T, U),
        (U, F, F),
        (U, U, U),
        (U, E, E),
        (E, T, E),
        (E, F, E),
        (E, U, E),
        (E, E, E),
    ],
)
def test_kleene_and_truth_table(left: TruthValue, right: TruthValue, expected: TruthValue) -> None:
    assert kleene_and(left, right) is expected
    p_l, f_l = ATOM_FOR_TRUTH[left]
    p_r, f_r = ATOM_FOR_TRUTH[right]
    # Use distinct variable names so facts merge cleanly
    facts = {**f_l, **{f"r_{k}": v for k, v in f_r.items()}}
    p_r_renamed = {**p_r, "var": f"r_{p_r['var']}"}
    node = evaluate_predicate({"op": "and", "args": [p_l, p_r_renamed]}, facts)
    assert node.truth is expected


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        (T, T, T),
        (T, F, T),
        (T, U, T),
        (T, E, E),
        (F, T, T),
        (F, F, F),
        (F, U, U),
        (F, E, E),
        (U, T, T),
        (U, F, U),
        (U, U, U),
        (U, E, E),
        (E, T, E),
        (E, F, E),
        (E, U, E),
        (E, E, E),
    ],
)
def test_kleene_or_truth_table(left: TruthValue, right: TruthValue, expected: TruthValue) -> None:
    assert kleene_or(left, right) is expected
    p_l, f_l = ATOM_FOR_TRUTH[left]
    p_r, f_r = ATOM_FOR_TRUTH[right]
    facts = {**f_l, **{f"r_{k}": v for k, v in f_r.items()}}
    p_r_renamed = {**p_r, "var": f"r_{p_r['var']}"}
    node = evaluate_predicate({"op": "or", "args": [p_l, p_r_renamed]}, facts)
    assert node.truth is expected


@pytest.mark.parametrize(
    ("ant", "cons", "expected"),
    [
        (T, T, T),
        (T, F, F),
        (T, U, U),
        (T, E, E),
        (F, T, T),
        (F, F, T),
        (F, U, T),
        (F, E, E),
        (U, T, T),
        (U, F, U),
        (U, U, U),
        (U, E, E),
        (E, T, E),
        (E, F, E),
        (E, U, E),
        (E, E, E),
    ],
)
def test_kleene_implies_truth_table(ant: TruthValue, cons: TruthValue, expected: TruthValue) -> None:
    assert kleene_implies(ant, cons) is expected
    p_l, f_l = ATOM_FOR_TRUTH[ant]
    p_r, f_r = ATOM_FOR_TRUTH[cons]
    facts = {**f_l, **{f"r_{k}": v for k, v in f_r.items()}}
    p_r_renamed = {**p_r, "var": f"r_{p_r['var']}"}
    node = evaluate_predicate({"op": "implies", "if": p_l, "then": p_r_renamed}, facts)
    assert node.truth is expected


def test_schema_covers_all_closed_operators() -> None:
    valid_samples: list[dict[str, object]] = [
        {"op": "and", "args": [{"op": "exists", "var": "a"}]},
        {"op": "or", "args": [{"op": "exists", "var": "a"}]},
        {"op": "not", "arg": {"op": "exists", "var": "a"}},
        {"op": "implies", "if": {"op": "exists", "var": "a"}, "then": {"op": "eq", "var": "b", "value": 1}},
        {"op": "eq", "var": "a", "value": True},
        {"op": "ne", "var": "a", "value": "RAW"},
        {"op": "lt", "var": "a", "value": 1.5},
        {"op": "le", "var": "a", "value": 2},
        {"op": "gt", "var": "a", "value": 0},
        {"op": "ge", "var": "a", "value": 2},
        {"op": "in", "var": "a", "values": ["classic", "sg"]},
        {"op": "between", "var": "a", "min": 0.0, "max": 1.0, "inclusive": False},
        {"op": "exists", "var": "a.b"},
        {"op": "exists_distinct", "var": "capture.polarization", "min": 2},
        {"op": "contains", "var": "a", "value": "clipped"},
        {
            "op": "count",
            "var": "captures",
            "min": 1,
            "where": {"op": "eq", "var": "captures.ok", "value": True},
        },
        {"op": "all", "var": "captures", "predicate": {"op": "lt", "var": "captures.dolp", "value": 0.5}},
        {"op": "any", "var": "captures", "predicate": {"op": "eq", "var": "captures.mode", "value": "pol"}},
    ]
    assert {sample["op"] for sample in valid_samples} == ALLOWED_OPERATORS
    for sample in valid_samples:
        SCHEMA_VALIDATOR.validate(sample)
        assert validate_predicate_structure(sample) == []


@pytest.mark.parametrize(
    "bad_predicate",
    [
        {"op": "eval", "expr": "1 == 1"},
        {"op": "and", "args": []},
        {"op": "not", "args": [{"op": "exists", "var": "a"}]},
        {"op": "eq", "var": "BadName", "value": 1},
        {"op": "lt", "var": "x", "value": True},
        {"op": "in", "var": "x", "values": []},
        {"op": "exists_distinct", "var": "capture.polarization"},
        {"op": "count", "var": "captures", "min": True},
        {"op": "eq", "var": "x", "value": 1, "extra": 2},
    ],
)
def test_invalid_predicates_rejected_by_both_schema_and_validator(bad_predicate: dict[str, object]) -> None:
    assert not SCHEMA_VALIDATOR.is_valid(bad_predicate)
    assert len(validate_predicate_structure(bad_predicate)) > 0
    assert evaluate_predicate(bad_predicate, {}).truth is TruthValue.ERROR
