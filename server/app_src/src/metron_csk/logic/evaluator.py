"""Four-valued Kleene predicate evaluator with explainable evaluation tree (design §7.1, ADR 0003)."""

from __future__ import annotations

from collections.abc import Hashable, Mapping
from dataclasses import dataclass
from typing import Any

from metron_csk.logic.ast import (
    validate_predicate_against_vocabulary,
    validate_predicate_structure,
)
from metron_csk.logic.types import (
    TruthValue,
    ValueType,
    kleene_and,
    kleene_implies,
    kleene_not,
    kleene_or,
)
from metron_csk.logic.vocabulary import (
    FactResolutionError,
    StateVocabulary,
    check_value_matches_type,
    is_finite_number,
    resolve_fact,
)


@dataclass(frozen=True, slots=True)
class EvalNode:
    """Node in the predicate evaluation tree for explanation and audit."""

    op: str
    truth: TruthValue
    var: str | None = None
    observed_value: Any = None
    missing_vars: tuple[str, ...] = ()
    error_detail: str | None = None
    children: tuple[EvalNode, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize the evaluation tree into a JSON-compatible dictionary."""
        data: dict[str, Any] = {
            "op": self.op,
            "truth": self.truth.value,
        }
        if self.var is not None:
            data["var"] = self.var
        if self.observed_value is not None:
            data["observed_value"] = self.observed_value
        if self.missing_vars:
            data["missing_vars"] = list(self.missing_vars)
        if self.error_detail is not None:
            data["error_detail"] = self.error_detail
        if self.children:
            data["children"] = [child.to_dict() for child in self.children]
        return data


def _collect_missing(children: tuple[EvalNode, ...]) -> tuple[str, ...]:
    missing: set[str] = set()
    for child in children:
        missing.update(child.missing_vars)
    return tuple(sorted(missing))


def _collect_first_error(children: tuple[EvalNode, ...]) -> str | None:
    for child in children:
        if child.truth is TruthValue.ERROR:
            return child.error_detail or f"Child '{child.op}' evaluated to error"
    return None


def _same_scalar_family(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool)
    if isinstance(a, str) or isinstance(b, str):
        return isinstance(a, str) and isinstance(b, str)
    return is_finite_number(a) and is_finite_number(b)


def _scalar_equal(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a is b
    if isinstance(a, str) or isinstance(b, str):
        return isinstance(a, str) and isinstance(b, str) and a == b
    return float(a) == float(b)


def evaluate_predicate(
    predicate: Any,
    facts: Mapping[str, Any],
    vocab: StateVocabulary | None = None,
) -> EvalNode:
    """Evaluate a predicate AST under four-valued Kleene logic.

    Never degrades malformed predicates, unknown variables (when vocab is supplied),
    or type mismatches to UNKNOWN: all such failures return TruthValue.ERROR.
    """
    issues = (
        validate_predicate_against_vocabulary(predicate, vocab)
        if vocab is not None
        else validate_predicate_structure(predicate)
    )
    if issues:
        first = issues[0]
        op = predicate.get("op", "<invalid>") if isinstance(predicate, Mapping) else "<invalid>"
        return EvalNode(
            op=str(op),
            truth=TruthValue.ERROR,
            error_detail=f"{first.path}: {first.message}",
        )

    assert isinstance(predicate, Mapping)
    return _eval_node(predicate, facts, vocab)


def _eval_node(
    node: Mapping[str, Any],
    facts: Mapping[str, Any],
    vocab: StateVocabulary | None,
) -> EvalNode:
    op: str = node["op"]

    if op == "and":
        children = tuple(_eval_node(child, facts, vocab) for child in node["args"])
        truth = TruthValue.TRUE
        for child in children:
            truth = kleene_and(truth, child.truth)
        return EvalNode(
            op=op,
            truth=truth,
            missing_vars=_collect_missing(children),
            error_detail=_collect_first_error(children) if truth is TruthValue.ERROR else None,
            children=children,
        )

    if op == "or":
        children = tuple(_eval_node(child, facts, vocab) for child in node["args"])
        truth = TruthValue.FALSE
        for child in children:
            truth = kleene_or(truth, child.truth)
        return EvalNode(
            op=op,
            truth=truth,
            missing_vars=_collect_missing(children),
            error_detail=_collect_first_error(children) if truth is TruthValue.ERROR else None,
            children=children,
        )

    if op == "not":
        child = _eval_node(node["arg"], facts, vocab)
        truth = kleene_not(child.truth)
        return EvalNode(
            op=op,
            truth=truth,
            missing_vars=child.missing_vars,
            error_detail=child.error_detail if truth is TruthValue.ERROR else None,
            children=(child,),
        )

    if op == "implies":
        ant = _eval_node(node["if"], facts, vocab)
        cons = _eval_node(node["then"], facts, vocab)
        children = (ant, cons)
        truth = kleene_implies(ant.truth, cons.truth)
        return EvalNode(
            op=op,
            truth=truth,
            missing_vars=_collect_missing(children),
            error_detail=_collect_first_error(children) if truth is TruthValue.ERROR else None,
            children=children,
        )

    var_name: str = node["var"]
    try:
        found, value = resolve_fact(facts, var_name)
    except FactResolutionError as exc:
        return EvalNode(
            op=op,
            truth=TruthValue.ERROR,
            var=var_name,
            error_detail=str(exc),
        )

    if not found:
        return EvalNode(
            op=op,
            truth=TruthValue.UNKNOWN,
            var=var_name,
            missing_vars=(var_name,),
        )

    if op == "exists":
        return _eval_exists(var_name, value, vocab)

    if value is None:
        return EvalNode(
            op=op,
            truth=TruthValue.UNKNOWN,
            var=var_name,
            observed_value=None,
            missing_vars=(var_name,),
        )

    if op == "exists_distinct":
        return _eval_exists_distinct(node, var_name, value, vocab)

    if vocab is not None:
        err = vocab.validate_fact_value(var_name, value)
        if err is not None:
            return EvalNode(
                op=op,
                truth=TruthValue.ERROR,
                var=var_name,
                observed_value=value,
                error_detail=err,
            )

    if op in ("eq", "ne"):
        return _eval_eq_ne(op, var_name, value, node["value"])

    if op in ("lt", "le", "gt", "ge"):
        return _eval_order(op, var_name, value, node["value"])

    if op == "in":
        return _eval_in(var_name, value, node["values"])

    if op == "between":
        return _eval_between(
            var_name,
            value,
            node["min"],
            node["max"],
            bool(node.get("inclusive", True)),
        )

    if op == "contains":
        return _eval_contains(var_name, value, node["value"])

    if op == "count":
        return _eval_count(node, var_name, value, facts, vocab)

    if op in ("all", "any"):
        return _eval_quantifier(op, node, var_name, value, facts, vocab)

    return EvalNode(
        op=op,
        truth=TruthValue.ERROR,
        var=var_name,
        error_detail=f"Unhandled operator '{op}'",
    )


def _eval_exists(var_name: str, value: Any, vocab: StateVocabulary | None) -> EvalNode:
    if value is None:
        return EvalNode(op="exists", truth=TruthValue.FALSE, var=var_name, observed_value=None)

    if vocab is not None:
        var_decl = vocab.get(var_name)
        if var_decl is not None and isinstance(value, list) and var_decl.value_type is not ValueType.LIST:
            # Projected dotted field from a collection (e.g. capture.polarization)
            non_null = [item for item in value if item is not None]
            for item in non_null:
                err = check_value_matches_type(var_decl, item)
                if err is not None:
                    return EvalNode(
                        op="exists",
                        truth=TruthValue.ERROR,
                        var=var_name,
                        observed_value=value,
                        error_detail=err,
                    )
            return EvalNode(
                op="exists",
                truth=TruthValue.TRUE if len(non_null) > 0 else TruthValue.FALSE,
                var=var_name,
                observed_value=value,
            )
        err = vocab.validate_fact_value(var_name, value)
        if err is not None:
            return EvalNode(
                op="exists",
                truth=TruthValue.ERROR,
                var=var_name,
                observed_value=value,
                error_detail=err,
            )

    if isinstance(value, (list, dict, str)):
        truth = TruthValue.TRUE if len(value) > 0 else TruthValue.FALSE
    else:
        truth = TruthValue.TRUE

    return EvalNode(op="exists", truth=truth, var=var_name, observed_value=value)


def _eval_exists_distinct(
    node: Mapping[str, Any],
    var_name: str,
    value: Any,
    vocab: StateVocabulary | None,
) -> EvalNode:
    items = value if isinstance(value, list) else [value]
    var_decl = vocab.get(var_name) if vocab is not None else None
    distinct: set[Hashable] = set()

    for item in items:
        if item is None:
            continue
        if var_decl is not None and var_decl.value_type is not ValueType.LIST:
            err = check_value_matches_type(var_decl, item)
            if err is not None:
                return EvalNode(
                    op="exists_distinct",
                    truth=TruthValue.ERROR,
                    var=var_name,
                    observed_value=value,
                    error_detail=err,
                )
        if isinstance(item, bool):
            key: Hashable = ("bool", item)
        elif is_finite_number(item):
            key = ("num", float(item))
        elif isinstance(item, Hashable):
            key = ("val", item)
        else:
            return EvalNode(
                op="exists_distinct",
                truth=TruthValue.ERROR,
                var=var_name,
                observed_value=value,
                error_detail=f"Unhashable element of type {type(item).__name__} in exists_distinct",
            )
        distinct.add(key)

    count = len(distinct)
    ok = True
    if "min" in node and count < int(node["min"]):
        ok = False
    if "max" in node and count > int(node["max"]):
        ok = False
    return EvalNode(
        op="exists_distinct",
        truth=TruthValue.TRUE if ok else TruthValue.FALSE,
        var=var_name,
        observed_value=count,
    )


def _eval_eq_ne(op: str, var_name: str, value: Any, literal: Any) -> EvalNode:
    if not _same_scalar_family(value, literal):
        return EvalNode(
            op=op,
            truth=TruthValue.ERROR,
            var=var_name,
            observed_value=value,
            error_detail=(
                f"Type mismatch in '{op}' for '{var_name}': "
                f"observed {type(value).__name__} vs literal {type(literal).__name__}"
            ),
        )
    eq = _scalar_equal(value, literal)
    matched = eq if op == "eq" else not eq
    return EvalNode(
        op=op,
        truth=TruthValue.TRUE if matched else TruthValue.FALSE,
        var=var_name,
        observed_value=value,
    )


def _eval_order(op: str, var_name: str, value: Any, literal: Any) -> EvalNode:
    if not is_finite_number(value):
        return EvalNode(
            op=op,
            truth=TruthValue.ERROR,
            var=var_name,
            observed_value=value,
            error_detail=f"Operator '{op}' expects finite numeric fact, got {value!r}",
        )
    lhs = float(value)
    rhs = float(literal)
    if op == "lt":
        matched = lhs < rhs
    elif op == "le":
        matched = lhs <= rhs
    elif op == "gt":
        matched = lhs > rhs
    else:
        matched = lhs >= rhs
    return EvalNode(
        op=op,
        truth=TruthValue.TRUE if matched else TruthValue.FALSE,
        var=var_name,
        observed_value=value,
    )


def _eval_in(var_name: str, value: Any, literals: list[Any]) -> EvalNode:
    if isinstance(value, (list, Mapping)):
        return EvalNode(
            op="in",
            truth=TruthValue.ERROR,
            var=var_name,
            observed_value=value,
            error_detail=f"Operator 'in' requires scalar fact, got {type(value).__name__}",
        )
    for lit in literals:
        if not _same_scalar_family(value, lit):
            return EvalNode(
                op="in",
                truth=TruthValue.ERROR,
                var=var_name,
                observed_value=value,
                error_detail=(
                    f"Type mismatch in 'in' for '{var_name}': "
                    f"observed {type(value).__name__} vs element {type(lit).__name__}"
                ),
            )
    matched = any(_scalar_equal(value, lit) for lit in literals)
    return EvalNode(
        op="in",
        truth=TruthValue.TRUE if matched else TruthValue.FALSE,
        var=var_name,
        observed_value=value,
    )


def _eval_between(
    var_name: str,
    value: Any,
    lo: Any,
    hi: Any,
    inclusive: bool,
) -> EvalNode:
    if not is_finite_number(value):
        return EvalNode(
            op="between",
            truth=TruthValue.ERROR,
            var=var_name,
            observed_value=value,
            error_detail=f"Operator 'between' expects finite numeric fact, got {value!r}",
        )
    num = float(value)
    lo_f = float(lo)
    hi_f = float(hi)
    matched = (lo_f <= num <= hi_f) if inclusive else (lo_f < num < hi_f)
    return EvalNode(
        op="between",
        truth=TruthValue.TRUE if matched else TruthValue.FALSE,
        var=var_name,
        observed_value=value,
    )


def _eval_contains(var_name: str, value: Any, needle: str) -> EvalNode:
    """TRUE if any message of a list of strings contains ``needle``, ignoring case (ADR 0009)."""
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return EvalNode(
            op="contains",
            truth=TruthValue.ERROR,
            var=var_name,
            observed_value=value,
            error_detail="Operator 'contains' requires a list of strings",
        )
    wanted = needle.casefold()
    found = any(wanted in item.casefold() for item in value)
    return EvalNode(
        op="contains",
        truth=TruthValue.TRUE if found else TruthValue.FALSE,
        var=var_name,
        observed_value=value,
    )


def _eval_count(
    node: Mapping[str, Any],
    var_name: str,
    value: Any,
    facts: Mapping[str, Any],
    vocab: StateVocabulary | None,
) -> EvalNode:
    if not isinstance(value, list):
        return EvalNode(
            op="count",
            truth=TruthValue.ERROR,
            var=var_name,
            observed_value=value,
            error_detail=f"Operator 'count' requires list fact, got {type(value).__name__}",
        )

    where = node.get("where")
    min_bound = node.get("min")
    max_bound = node.get("max")

    if where is None:
        n = len(value)
        ok = True
        if min_bound is not None and n < int(min_bound):
            ok = False
        if max_bound is not None and n > int(max_bound):
            ok = False
        return EvalNode(
            op="count",
            truth=TruthValue.TRUE if ok else TruthValue.FALSE,
            var=var_name,
            observed_value=n,
        )

    children: list[EvalNode] = []
    true_count = 0
    unknown_count = 0
    for elem in value:
        item_facts = dict(facts)
        item_facts[var_name] = elem
        child = _eval_node(where, item_facts, vocab)
        children.append(child)
        if child.truth is TruthValue.ERROR:
            return EvalNode(
                op="count",
                truth=TruthValue.ERROR,
                var=var_name,
                observed_value=len(value),
                missing_vars=_collect_missing(tuple(children)),
                error_detail=child.error_detail,
                children=tuple(children),
            )
        if child.truth is TruthValue.TRUE:
            true_count += 1
        elif child.truth is TruthValue.UNKNOWN:
            unknown_count += 1

    max_possible = true_count + unknown_count
    if (max_bound is not None and true_count > int(max_bound)) or (
        min_bound is not None and max_possible < int(min_bound)
    ):
        truth = TruthValue.FALSE
    elif (min_bound is None or true_count >= int(min_bound)) and (
        max_bound is None or max_possible <= int(max_bound)
    ):
        truth = TruthValue.TRUE
    else:
        truth = TruthValue.UNKNOWN

    children_tuple = tuple(children)
    return EvalNode(
        op="count",
        truth=truth,
        var=var_name,
        observed_value=true_count,
        missing_vars=_collect_missing(children_tuple),
        children=children_tuple,
    )


def _eval_quantifier(
    op: str,
    node: Mapping[str, Any],
    var_name: str,
    value: Any,
    facts: Mapping[str, Any],
    vocab: StateVocabulary | None,
) -> EvalNode:
    if not isinstance(value, list):
        return EvalNode(
            op=op,
            truth=TruthValue.ERROR,
            var=var_name,
            observed_value=value,
            error_detail=f"Operator '{op}' requires list fact, got {type(value).__name__}",
        )

    inner = node["predicate"]
    children: list[EvalNode] = []
    truth = TruthValue.TRUE if op == "all" else TruthValue.FALSE
    combine = kleene_and if op == "all" else kleene_or

    for elem in value:
        item_facts = dict(facts)
        item_facts[var_name] = elem
        child = _eval_node(inner, item_facts, vocab)
        children.append(child)
        truth = combine(truth, child.truth)

    children_tuple = tuple(children)
    return EvalNode(
        op=op,
        truth=truth,
        var=var_name,
        observed_value=len(value),
        missing_vars=_collect_missing(children_tuple),
        error_detail=_collect_first_error(children_tuple) if truth is TruthValue.ERROR else None,
        children=children_tuple,
    )
