"""Closed state vocabulary and fact resolution (design §6.4, ADR 0004)."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, TypeGuard

from metron_csk.logic.types import ValueType, VarScope, VarSource

VAR_NAME_RE = re.compile(r"^[a-z][a-z0-9_.]*$")


class FactResolutionError(ValueError):
    """Raised when resolving a dotted fact path encounters an incompatible container type."""


def is_strict_int(value: Any) -> TypeGuard[int]:
    """Return True if value is an int and NOT a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


def is_finite_number(value: Any) -> bool:
    """Return True if value is a finite int or float and NOT a bool."""
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return math.isfinite(float(value))
    return False


def check_value_matches_type(var: StateVar, value: Any) -> str | None:
    """Validate a non-None value against a StateVar declaration.

    Returns an error string if invalid, or None if valid.
    """
    vt = var.value_type
    if vt is ValueType.BOOL:
        if not isinstance(value, bool):
            return f"Variable '{var.var_name}' expects bool, got {type(value).__name__}"
        return None

    if vt is ValueType.INT:
        if not is_strict_int(value):
            return f"Variable '{var.var_name}' expects int, got {type(value).__name__}"
        return _check_numeric_bounds(var, float(value))

    if vt is ValueType.FLOAT:
        if not is_finite_number(value):
            return f"Variable '{var.var_name}' expects finite float, got {type(value).__name__}"
        return _check_numeric_bounds(var, float(value))

    if vt is ValueType.ENUM:
        if not isinstance(value, str):
            return f"Variable '{var.var_name}' expects enum string, got {type(value).__name__}"
        if value not in var.enum_values:
            return (
                f"Variable '{var.var_name}' value {value!r} not in enum domain "
                f"{list(var.enum_values)}"
            )
        return None

    if vt in (ValueType.STRING, ValueType.PATH):
        if not isinstance(value, str):
            return f"Variable '{var.var_name}' expects {vt.value}, got {type(value).__name__}"
        return None

    if vt is ValueType.LIST:
        if not isinstance(value, list):
            return f"Variable '{var.var_name}' expects list, got {type(value).__name__}"
        return None

    if vt is ValueType.OBJECT:
        if not isinstance(value, Mapping):
            return f"Variable '{var.var_name}' expects object, got {type(value).__name__}"
        return None

    return f"Unsupported value_type {vt!r} on '{var.var_name}'"


def _check_numeric_bounds(var: StateVar, numeric_value: float) -> str | None:
    if var.min_value is not None and numeric_value < var.min_value:
        return (
            f"Variable '{var.var_name}' value {numeric_value} is below min_value {var.min_value}"
        )
    if var.max_value is not None and numeric_value > var.max_value:
        return (
            f"Variable '{var.var_name}' value {numeric_value} is above max_value {var.max_value}"
        )
    return None


@dataclass(frozen=True, slots=True)
class StateVar:
    """Declaration of a single state variable in the closed vocabulary."""

    var_name: str
    value_type: ValueType
    enum_values: tuple[str, ...] = ()
    unit: str | None = None
    min_value: float | None = None
    max_value: float | None = None
    scope: VarScope | None = None
    source: VarSource | None = None
    entity_id: str | None = None

    def __post_init__(self) -> None:
        if not VAR_NAME_RE.match(self.var_name):
            raise ValueError(
                f"Invalid state variable name {self.var_name!r}; must match {VAR_NAME_RE.pattern}"
            )
        if self.value_type is ValueType.ENUM and not self.enum_values:
            raise ValueError(f"Enum variable '{self.var_name}' must declare non-empty enum_values")
        if self.value_type is not ValueType.ENUM and self.enum_values:
            raise ValueError(
                f"Non-enum variable '{self.var_name}' ({self.value_type.value}) cannot declare enum_values"
            )
        if (
            self.min_value is not None
            and self.max_value is not None
            and self.min_value > self.max_value
        ):
            raise ValueError(
                f"Variable '{self.var_name}' has min_value ({self.min_value}) > max_value ({self.max_value})"
            )


class StateVocabulary:
    """Immutable closed registry of state variables."""

    def __init__(self, variables: Iterable[StateVar]) -> None:
        by_name: dict[str, StateVar] = {}
        for var in variables:
            if var.var_name in by_name:
                raise ValueError(f"Duplicate state variable '{var.var_name}' in vocabulary")
            by_name[var.var_name] = var
        self._vars = by_name

    def __contains__(self, var_name: str) -> bool:
        return var_name in self._vars

    def __len__(self) -> int:
        return len(self._vars)

    def get(self, var_name: str) -> StateVar | None:
        return self._vars.get(var_name)

    def require(self, var_name: str) -> StateVar:
        var = self._vars.get(var_name)
        if var is None:
            raise KeyError(f"Unknown state variable '{var_name}'")
        return var

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._vars))

    def validate_fact_value(self, var_name: str, value: Any) -> str | None:
        """Validate a single observed fact value against the vocabulary."""
        var = self._vars.get(var_name)
        if var is None:
            return f"Unknown state variable '{var_name}'"
        if value is None:
            return None
        return check_value_matches_type(var, value)


def resolve_fact(facts: Mapping[str, Any], var_name: str) -> tuple[bool, Any]:
    """Resolve a variable name against flat or nested facts.

    Returns (found, value). Raises FactResolutionError if traversal hits an incompatible type.
    """
    if var_name in facts:
        return True, facts[var_name]

    if "." not in var_name:
        return False, None

    parts = var_name.split(".")
    current: Any = facts
    for idx, seg in enumerate(parts):
        if isinstance(current, Mapping):
            if seg not in current:
                return False, None
            current = current[seg]
            continue

        if isinstance(current, list):
            if idx != len(parts) - 1:
                raise FactResolutionError(
                    f"Cannot traverse nested segment '{seg}' across list in '{var_name}'"
                )
            if not current:
                return True, []
            projected: list[Any] = []
            saw_field = False
            for item in current:
                if not isinstance(item, Mapping):
                    raise FactResolutionError(
                        f"Expected mapping elements in collection for '{var_name}', "
                        f"got {type(item).__name__}"
                    )
                if seg in item:
                    saw_field = True
                    projected.append(item[seg])
                else:
                    projected.append(None)
            if not saw_field:
                return False, None
            return True, projected

        raise FactResolutionError(
            f"Cannot traverse segment '{seg}' on {type(current).__name__} in '{var_name}'"
        )

    return True, current
