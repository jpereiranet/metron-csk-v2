"""Predicate AST structural and static vocabulary validation (design §7.1)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from metron_csk.logic.types import ValueType
from metron_csk.logic.vocabulary import (
    VAR_NAME_RE,
    StateVar,
    StateVocabulary,
    check_value_matches_type,
    is_finite_number,
    is_strict_int,
)

ALLOWED_OPERATORS: frozenset[str] = frozenset(
    {
        "and",
        "or",
        "not",
        "implies",
        "eq",
        "ne",
        "lt",
        "le",
        "gt",
        "ge",
        "in",
        "between",
        "exists",
        "exists_distinct",
        "contains",
        "count",
        "all",
        "any",
    }
)

_SCALAR_TYPES: frozenset[ValueType] = frozenset(
    {
        ValueType.BOOL,
        ValueType.INT,
        ValueType.FLOAT,
        ValueType.ENUM,
        ValueType.STRING,
        ValueType.PATH,
    }
)


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """A single structural or semantic validation error in a predicate AST."""

    path: str
    code: str
    message: str


def _is_valid_scalar(value: Any) -> bool:
    if isinstance(value, (bool, str)):
        return True
    return is_finite_number(value)


def _check_exact_keys(
    node: Mapping[str, Any],
    required: frozenset[str],
    optional: frozenset[str],
    path: str,
    issues: list[ValidationIssue],
) -> bool:
    keys = set(node.keys())
    missing = required - keys
    extra = keys - (required | optional)
    ok = True
    for key in sorted(missing):
        issues.append(
            ValidationIssue(path=path, code="missing_field", message=f"Missing required field '{key}'")
        )
        ok = False
    for key in sorted(extra):
        issues.append(
            ValidationIssue(path=path, code="unexpected_field", message=f"Unexpected field '{key}'")
        )
        ok = False
    return ok


def validate_predicate_structure(node: Any, path: str = "$") -> list[ValidationIssue]:
    """Validate predicate AST structure against the closed operator grammar."""
    issues: list[ValidationIssue] = []
    _validate_structure_rec(node, path, issues)
    return issues


def _validate_structure_rec(node: Any, path: str, issues: list[ValidationIssue]) -> None:
    if not isinstance(node, Mapping):
        issues.append(
            ValidationIssue(
                path=path,
                code="invalid_node",
                message=f"Predicate node must be an object, got {type(node).__name__}",
            )
        )
        return

    op = node.get("op")
    if not isinstance(op, str) or op not in ALLOWED_OPERATORS:
        issues.append(
            ValidationIssue(
                path=f"{path}.op",
                code="unknown_operator",
                message=f"Unsupported or missing operator {op!r}",
            )
        )
        return

    if op in ("and", "or"):
        if not _check_exact_keys(node, frozenset({"op", "args"}), frozenset(), path, issues):
            return
        args = node["args"]
        if not isinstance(args, list) or len(args) == 0:
            issues.append(
                ValidationIssue(
                    path=f"{path}.args",
                    code="invalid_args",
                    message=f"Operator '{op}' requires a non-empty list of child predicates",
                )
            )
            return
        for idx, child in enumerate(args):
            _validate_structure_rec(child, f"{path}.args[{idx}]", issues)
        return

    if op == "not":
        if not _check_exact_keys(node, frozenset({"op", "arg"}), frozenset(), path, issues):
            return
        _validate_structure_rec(node["arg"], f"{path}.arg", issues)
        return

    if op == "implies":
        if not _check_exact_keys(node, frozenset({"op", "if", "then"}), frozenset(), path, issues):
            return
        _validate_structure_rec(node["if"], f"{path}.if", issues)
        _validate_structure_rec(node["then"], f"{path}.then", issues)
        return

    var = node.get("var")
    if not isinstance(var, str) or not VAR_NAME_RE.match(var):
        issues.append(
            ValidationIssue(
                path=f"{path}.var",
                code="invalid_var_name",
                message=f"Invalid variable name {var!r}",
            )
        )

    if op in ("eq", "ne"):
        if not _check_exact_keys(node, frozenset({"op", "var", "value"}), frozenset(), path, issues):
            return
        if not _is_valid_scalar(node["value"]):
            issues.append(
                ValidationIssue(
                    path=f"{path}.value",
                    code="invalid_literal",
                    message=f"Operator '{op}' requires a scalar literal, got {type(node['value']).__name__}",
                )
            )
        return

    if op in ("lt", "le", "gt", "ge"):
        if not _check_exact_keys(node, frozenset({"op", "var", "value"}), frozenset(), path, issues):
            return
        if not is_finite_number(node["value"]):
            issues.append(
                ValidationIssue(
                    path=f"{path}.value",
                    code="invalid_number",
                    message=f"Operator '{op}' requires a finite number, got {node['value']!r}",
                )
            )
        return

    if op == "in":
        if not _check_exact_keys(node, frozenset({"op", "var", "values"}), frozenset(), path, issues):
            return
        values = node["values"]
        if not isinstance(values, list) or len(values) == 0:
            issues.append(
                ValidationIssue(
                    path=f"{path}.values",
                    code="invalid_values",
                    message="Operator 'in' requires a non-empty list of scalar literals",
                )
            )
            return
        for idx, item in enumerate(values):
            if not _is_valid_scalar(item):
                issues.append(
                    ValidationIssue(
                        path=f"{path}.values[{idx}]",
                        code="invalid_literal",
                        message=f"Operator 'in' element must be scalar, got {type(item).__name__}",
                    )
                )
        return

    if op == "between":
        if not _check_exact_keys(
            node, frozenset({"op", "var", "min", "max"}), frozenset({"inclusive"}), path, issues
        ):
            return
        lo, hi = node["min"], node["max"]
        if not is_finite_number(lo):
            issues.append(
                ValidationIssue(
                    path=f"{path}.min", code="invalid_number", message="min must be finite number"
                )
            )
        if not is_finite_number(hi):
            issues.append(
                ValidationIssue(
                    path=f"{path}.max", code="invalid_number", message="max must be finite number"
                )
            )
        if is_finite_number(lo) and is_finite_number(hi) and float(lo) > float(hi):
            issues.append(
                ValidationIssue(
                    path=path,
                    code="invalid_range",
                    message=f"between min ({lo}) cannot exceed max ({hi})",
                )
            )
        if "inclusive" in node and not isinstance(node["inclusive"], bool):
            issues.append(
                ValidationIssue(
                    path=f"{path}.inclusive",
                    code="invalid_type",
                    message="inclusive must be a boolean",
                )
            )
        return

    if op == "exists":
        _check_exact_keys(node, frozenset({"op", "var"}), frozenset(), path, issues)
        return

    if op == "contains":
        if not _check_exact_keys(node, frozenset({"op", "var", "value"}), frozenset(), path, issues):
            return
        needle = node["value"]
        if not isinstance(needle, str) or not needle.strip():
            issues.append(
                ValidationIssue(
                    path=f"{path}.value",
                    code="invalid_literal",
                    message="Operator 'contains' requires a non-blank string literal",
                )
            )
        return

    if op == "exists_distinct":
        if not _check_exact_keys(
            node, frozenset({"op", "var"}), frozenset({"min", "max"}), path, issues
        ):
            return
        _validate_int_bounds(node, path, issues)
        return

    if op == "count":
        if not _check_exact_keys(
            node, frozenset({"op", "var"}), frozenset({"min", "max", "where"}), path, issues
        ):
            return
        _validate_int_bounds(node, path, issues)
        if "where" in node:
            _validate_structure_rec(node["where"], f"{path}.where", issues)
        return

    if op in ("all", "any"):
        if not _check_exact_keys(node, frozenset({"op", "var", "predicate"}), frozenset(), path, issues):
            return
        _validate_structure_rec(node["predicate"], f"{path}.predicate", issues)


def _validate_int_bounds(
    node: Mapping[str, Any], path: str, issues: list[ValidationIssue]
) -> None:
    has_min = "min" in node
    has_max = "max" in node
    if not has_min and not has_max:
        issues.append(
            ValidationIssue(
                path=path,
                code="missing_bounds",
                message=f"Operator '{node['op']}' requires at least 'min' or 'max'",
            )
        )
        return
    lo = node.get("min")
    hi = node.get("max")
    if has_min and (not is_strict_int(lo) or lo < 0):
        issues.append(
            ValidationIssue(
                path=f"{path}.min",
                code="invalid_bound",
                message="min must be a non-negative integer",
            )
        )
    if has_max and (not is_strict_int(hi) or hi < 0):
        issues.append(
            ValidationIssue(
                path=f"{path}.max",
                code="invalid_bound",
                message="max must be a non-negative integer",
            )
        )
    if (
        has_min
        and has_max
        and is_strict_int(lo)
        and is_strict_int(hi)
        and lo >= 0
        and hi >= 0
        and lo > hi
    ):
        issues.append(
            ValidationIssue(
                path=path,
                code="invalid_range",
                message=f"min ({lo}) cannot exceed max ({hi})",
            )
        )


def validate_predicate_against_vocabulary(
    node: Any, vocab: StateVocabulary, path: str = "$"
) -> list[ValidationIssue]:
    """Validate predicate structure and statically check variables, types and domains."""
    issues = validate_predicate_structure(node, path=path)
    if issues:
        return issues
    assert isinstance(node, Mapping)
    _validate_vocab_rec(node, vocab, path, issues)
    return issues


def _validate_literal_for_var(
    var_decl: StateVar, value: Any, path: str, issues: list[ValidationIssue]
) -> None:
    if var_decl.value_type not in _SCALAR_TYPES:
        issues.append(
            ValidationIssue(
                path=path,
                code="incompatible_var_type",
                message=(
                    f"Scalar comparison is not allowed on {var_decl.value_type.value} "
                    f"variable '{var_decl.var_name}'"
                ),
            )
        )
        return
    err = check_value_matches_type(var_decl, value)
    if err is not None:
        issues.append(ValidationIssue(path=path, code="type_or_domain_mismatch", message=err))


def _validate_vocab_rec(
    node: Mapping[str, Any], vocab: StateVocabulary, path: str, issues: list[ValidationIssue]
) -> None:
    op = node["op"]
    if op in ("and", "or"):
        for idx, child in enumerate(node["args"]):
            _validate_vocab_rec(child, vocab, f"{path}.args[{idx}]", issues)
        return
    if op == "not":
        _validate_vocab_rec(node["arg"], vocab, f"{path}.arg", issues)
        return
    if op == "implies":
        _validate_vocab_rec(node["if"], vocab, f"{path}.if", issues)
        _validate_vocab_rec(node["then"], vocab, f"{path}.then", issues)
        return

    var_name = node["var"]
    var_decl = vocab.get(var_name)
    if var_decl is None:
        issues.append(
            ValidationIssue(
                path=f"{path}.var",
                code="unknown_variable",
                message=f"State variable '{var_name}' is not declared in state_vars",
            )
        )
        return

    if op in ("eq", "ne"):
        _validate_literal_for_var(var_decl, node["value"], f"{path}.value", issues)
        return

    if op in ("lt", "le", "gt", "ge"):
        if var_decl.value_type not in (ValueType.INT, ValueType.FLOAT):
            issues.append(
                ValidationIssue(
                    path=f"{path}.var",
                    code="incompatible_var_type",
                    message=(
                        f"Numeric operator '{op}' requires int or float variable, "
                        f"got '{var_decl.var_name}' ({var_decl.value_type.value})"
                    ),
                )
            )
        return

    if op == "between":
        if var_decl.value_type not in (ValueType.INT, ValueType.FLOAT):
            issues.append(
                ValidationIssue(
                    path=f"{path}.var",
                    code="incompatible_var_type",
                    message=(
                        f"Operator 'between' requires int or float variable, "
                        f"got '{var_decl.var_name}' ({var_decl.value_type.value})"
                    ),
                )
            )
        return

    if op == "in":
        for idx, item in enumerate(node["values"]):
            _validate_literal_for_var(var_decl, item, f"{path}.values[{idx}]", issues)
        return

    if op == "exists":
        return

    if op == "exists_distinct":
        if var_decl.value_type is ValueType.OBJECT:
            issues.append(
                ValidationIssue(
                    path=f"{path}.var",
                    code="incompatible_var_type",
                    message=f"Operator 'exists_distinct' cannot operate on object '{var_decl.var_name}'",
                )
            )
        return

    if op == "contains":
        if var_decl.value_type is not ValueType.LIST:
            issues.append(
                ValidationIssue(
                    path=f"{path}.var",
                    code="incompatible_var_type",
                    message=(
                        f"Operator 'contains' requires list variable, "
                        f"got '{var_decl.var_name}' ({var_decl.value_type.value})"
                    ),
                )
            )
        return

    if op == "count":
        if var_decl.value_type is not ValueType.LIST:
            issues.append(
                ValidationIssue(
                    path=f"{path}.var",
                    code="incompatible_var_type",
                    message=(
                        f"Operator 'count' requires list variable, "
                        f"got '{var_decl.var_name}' ({var_decl.value_type.value})"
                    ),
                )
            )
        if "where" in node:
            _validate_vocab_rec(node["where"], vocab, f"{path}.where", issues)
        return

    if op in ("all", "any"):
        if var_decl.value_type is not ValueType.LIST:
            issues.append(
                ValidationIssue(
                    path=f"{path}.var",
                    code="incompatible_var_type",
                    message=(
                        f"Operator '{op}' requires list variable, "
                        f"got '{var_decl.var_name}' ({var_decl.value_type.value})"
                    ),
                )
            )
        _validate_vocab_rec(node["predicate"], vocab, f"{path}.predicate", issues)


def extract_predicate_vars(node: Mapping[str, Any]) -> frozenset[str]:
    """Extract all declared variable names referenced anywhere in a structurally valid predicate AST."""
    found: set[str] = set()
    _extract_vars_rec(node, found)
    return frozenset(found)


def _extract_vars_rec(node: Mapping[str, Any], out: set[str]) -> None:
    op = node.get("op")
    if op in ("and", "or"):
        for child in node.get("args", []):
            if isinstance(child, Mapping):
                _extract_vars_rec(child, out)
    elif op == "not":
        arg = node.get("arg")
        if isinstance(arg, Mapping):
            _extract_vars_rec(arg, out)
    elif op == "implies":
        for key in ("if", "then"):
            branch = node.get(key)
            if isinstance(branch, Mapping):
                _extract_vars_rec(branch, out)
    else:
        var = node.get("var")
        if isinstance(var, str):
            out.add(var)
        if op == "count" and isinstance(node.get("where"), Mapping):
            _extract_vars_rec(node["where"], out)
        elif op in ("all", "any") and isinstance(node.get("predicate"), Mapping):
            _extract_vars_rec(node["predicate"], out)
