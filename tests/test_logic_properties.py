"""Property-based tests for four-valued Kleene logic and determinism (M1)."""

from __future__ import annotations

from typing import Any

from hypothesis import given
from hypothesis import strategies as st

from metron_csk.logic import (
    StateVar,
    StateVocabulary,
    TruthValue,
    ValueType,
    evaluate_predicate,
    kleene_and,
    kleene_implies,
    kleene_not,
    kleene_or,
)

TRUTH_ST = st.sampled_from(list(TruthValue))

VOCAB = StateVocabulary(
    [
        StateVar("flag", ValueType.BOOL),
        StateVar("count_n", ValueType.INT, min_value=0),
        StateVar("ratio", ValueType.FLOAT, min_value=0.0, max_value=1.0),
        StateVar("mode", ValueType.ENUM, enum_values=("RAW", "TIFF", "DNG")),
    ]
)


def _atomic_pred_strategy() -> st.SearchStrategy[dict[str, Any]]:
    return st.one_of(
        st.builds(lambda v: {"op": "eq", "var": "flag", "value": v}, st.booleans()),
        st.builds(lambda v: {"op": "ge", "var": "count_n", "value": v}, st.integers(0, 10)),
        st.builds(
            lambda lo, hi: {"op": "between", "var": "ratio", "min": lo, "max": lo + hi},
            st.floats(0.0, 0.5, allow_nan=False, allow_infinity=False),
            st.floats(0.0, 0.5, allow_nan=False, allow_infinity=False),
        ),
        st.builds(
            lambda vals: {"op": "in", "var": "mode", "values": vals},
            st.lists(st.sampled_from(["RAW", "TIFF", "DNG"]), min_size=1, max_size=3),
        ),
    )


PRED_ST: st.SearchStrategy[dict[str, Any]] = st.recursive(
    _atomic_pred_strategy(),
    lambda children: st.one_of(
        st.builds(lambda args: {"op": "and", "args": args}, st.lists(children, min_size=1, max_size=3)),
        st.builds(lambda args: {"op": "or", "args": args}, st.lists(children, min_size=1, max_size=3)),
        st.builds(lambda arg: {"op": "not", "arg": arg}, children),
        st.builds(lambda a, b: {"op": "implies", "if": a, "then": b}, children, children),
    ),
    max_leaves=10,
)

FACTS_ST = st.fixed_dictionaries(
    {},
    optional={
        "flag": st.booleans(),
        "count_n": st.integers(0, 10),
        "ratio": st.floats(0.0, 1.0, allow_nan=False, allow_infinity=False),
        "mode": st.sampled_from(["RAW", "TIFF", "DNG"]),
    },
)


@given(a=TRUTH_ST)
def test_double_negation(a: TruthValue) -> None:
    assert kleene_not(kleene_not(a)) is a


@given(a=TRUTH_ST, b=TRUTH_ST)
def test_de_morgan_laws(a: TruthValue, b: TruthValue) -> None:
    assert kleene_not(kleene_and(a, b)) is kleene_or(kleene_not(a), kleene_not(b))
    assert kleene_not(kleene_or(a, b)) is kleene_and(kleene_not(a), kleene_not(b))


@given(a=TRUTH_ST, b=TRUTH_ST)
def test_commutativity_and_or(a: TruthValue, b: TruthValue) -> None:
    assert kleene_and(a, b) is kleene_and(b, a)
    assert kleene_or(a, b) is kleene_or(b, a)


@given(a=TRUTH_ST, b=TRUTH_ST, c=TRUTH_ST)
def test_associativity_and_or(a: TruthValue, b: TruthValue, c: TruthValue) -> None:
    assert kleene_and(kleene_and(a, b), c) is kleene_and(a, kleene_and(b, c))
    assert kleene_or(kleene_or(a, b), c) is kleene_or(a, kleene_or(b, c))


@given(a=TRUTH_ST)
def test_idempotence_and_or(a: TruthValue) -> None:
    assert kleene_and(a, a) is a
    assert kleene_or(a, a) is a


@given(a=TRUTH_ST, b=TRUTH_ST)
def test_implication_definition(a: TruthValue, b: TruthValue) -> None:
    assert kleene_implies(a, b) is kleene_or(kleene_not(a), b)


@given(pred=PRED_ST, facts=FACTS_ST)
def test_ast_evaluation_is_deterministic_and_never_errors_on_valid_inputs(
    pred: dict[str, Any], facts: dict[str, Any]
) -> None:
    res1 = evaluate_predicate(pred, facts, vocab=VOCAB)
    res2 = evaluate_predicate(pred, facts, vocab=VOCAB)
    assert res1 == res2
    assert res1.to_dict() == res2.to_dict()
    assert res1.truth in {TruthValue.TRUE, TruthValue.FALSE, TruthValue.UNKNOWN}


@given(pred=PRED_ST, base_facts=FACTS_ST, extra_facts=FACTS_ST)
def test_knowledge_monotonicity(
    pred: dict[str, Any], base_facts: dict[str, Any], extra_facts: dict[str, Any]
) -> None:
    """Adding missing facts can resolve UNKNOWN to TRUE/FALSE, never flipping TRUE<->FALSE."""
    extended = {**extra_facts, **base_facts}
    r_base = evaluate_predicate(pred, base_facts, vocab=VOCAB)
    r_ext = evaluate_predicate(pred, extended, vocab=VOCAB)
    if r_base.truth is TruthValue.TRUE:
        assert r_ext.truth is TruthValue.TRUE
    elif r_base.truth is TruthValue.FALSE:
        assert r_ext.truth is TruthValue.FALSE
