"""Core enums and Kleene four-valued truth operations (pure, deterministic)."""

from __future__ import annotations

from enum import StrEnum


class TruthValue(StrEnum):
    """Four-valued logic outcome (design §7.1, ADR 0003)."""

    TRUE = "true"
    FALSE = "false"
    UNKNOWN = "unknown"
    ERROR = "error"


class RuleScope(StrEnum):
    """Rule applicability and enforcement scopes (design §6.4)."""

    APPLICABILITY = "applicability"
    PRECONDITION = "precondition"
    ACCEPTANCE = "acceptance"
    COMPLIANCE = "compliance"
    INTERPRETATION = "interpretation"
    SAFETY = "safety"


class OnUnknownPolicy(StrEnum):
    """Action policy when a rule evaluates to UNKNOWN (design §7.1)."""

    BLOCK = "block"
    WARN = "warn"
    ASK = "ask"
    IGNORE = "ignore"


class Severity(StrEnum):
    """Diagnostic and rule severity levels (design §6.4)."""

    INFO = "info"
    WARN = "warn"
    ERROR = "error"
    BLOCK = "block"


class ComplianceVerdict(StrEnum):
    """Fail-closed compliance audit verdict (ADR 0003)."""

    PASS = "PASS"
    FAIL = "FAIL"
    INCONCLUSIVE = "INCONCLUSIVE"


class ValueType(StrEnum):
    """Closed state variable value types (design §6.4)."""

    BOOL = "bool"
    INT = "int"
    FLOAT = "float"
    ENUM = "enum"
    STRING = "string"
    PATH = "path"
    LIST = "list"
    OBJECT = "object"


class VarScope(StrEnum):
    """Lifecycle scope of a state variable (design §6.4)."""

    SESSION = "session"
    CAPTURE = "capture"
    DATASET = "dataset"
    MODEL = "model"
    PROFILE = "profile"
    GLOBAL = "global"


class VarSource(StrEnum):
    """Provenance category of a state variable (design §6.4)."""

    APP_STATE = "app_state"
    TOOL_OUTPUT = "tool_output"
    USER_INPUT = "user_input"
    DERIVED = "derived"
    CONFIG = "config"


FAIL_CLOSED_SCOPES: frozenset[RuleScope] = frozenset({RuleScope.SAFETY, RuleScope.COMPLIANCE})
FAIL_CLOSED_POLICIES: frozenset[OnUnknownPolicy] = frozenset(
    {OnUnknownPolicy.BLOCK, OnUnknownPolicy.ASK}
)


def kleene_not(value: TruthValue) -> TruthValue:
    """Four-valued negation: preserves ERROR and UNKNOWN, flips TRUE/FALSE."""
    if value is TruthValue.ERROR:
        return TruthValue.ERROR
    if value is TruthValue.UNKNOWN:
        return TruthValue.UNKNOWN
    return TruthValue.FALSE if value is TruthValue.TRUE else TruthValue.TRUE


def kleene_and(left: TruthValue, right: TruthValue) -> TruthValue:
    """Strict-error Kleene conjunction.

    ERROR dominates all values so malformed predicates are never masked by short-circuiting.
    Among {TRUE, FALSE, UNKNOWN}, standard Kleene conjunction applies.
    """
    if left is TruthValue.ERROR or right is TruthValue.ERROR:
        return TruthValue.ERROR
    if left is TruthValue.FALSE or right is TruthValue.FALSE:
        return TruthValue.FALSE
    if left is TruthValue.UNKNOWN or right is TruthValue.UNKNOWN:
        return TruthValue.UNKNOWN
    return TruthValue.TRUE


def kleene_or(left: TruthValue, right: TruthValue) -> TruthValue:
    """Strict-error Kleene disjunction.

    ERROR dominates all values so malformed predicates are never masked by short-circuiting.
    Among {TRUE, FALSE, UNKNOWN}, standard Kleene disjunction applies.
    """
    if left is TruthValue.ERROR or right is TruthValue.ERROR:
        return TruthValue.ERROR
    if left is TruthValue.TRUE or right is TruthValue.TRUE:
        return TruthValue.TRUE
    if left is TruthValue.UNKNOWN or right is TruthValue.UNKNOWN:
        return TruthValue.UNKNOWN
    return TruthValue.FALSE


def kleene_implies(antecedent: TruthValue, consequent: TruthValue) -> TruthValue:
    """Four-valued implication defined as (not antecedent) or consequent."""
    return kleene_or(kleene_not(antecedent), consequent)
