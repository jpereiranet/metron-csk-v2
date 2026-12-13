"""Rule evaluation, fail-closed policies, and compliance verdicts (design §7.1, ADR 0003)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from metron_csk.logic.evaluator import EvalNode, evaluate_predicate
from metron_csk.logic.types import (
    FAIL_CLOSED_POLICIES,
    FAIL_CLOSED_SCOPES,
    ComplianceVerdict,
    OnUnknownPolicy,
    RuleScope,
    Severity,
    TruthValue,
)
from metron_csk.logic.vocabulary import StateVocabulary


class RuleOutcome(StrEnum):
    """Operational outcome of evaluating a single rule against facts."""

    SATISFIED = "satisfied"
    VIOLATED = "violated"
    BLOCKED = "blocked"
    ASK = "ask"
    WARN = "warn"
    IGNORED = "ignored"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class RuleSpec:
    """Declarative rule specification matching csk_logic.rules (design §6.4)."""

    entity_id: str
    version: str
    scope: RuleScope
    predicate: Mapping[str, Any]
    on_true: str
    on_false: str
    on_unknown: OnUnknownPolicy = OnUnknownPolicy.BLOCK
    severity: Severity = Severity.ERROR
    std_entity: str | None = None

    def __post_init__(self) -> None:
        if self.scope in FAIL_CLOSED_SCOPES and self.on_unknown not in FAIL_CLOSED_POLICIES:
            raise ValueError(
                f"Fail-closed scope '{self.scope.value}' only permits on_unknown in "
                f"{{'block', 'ask'}}, got '{self.on_unknown.value}'"
            )


@dataclass(frozen=True, slots=True)
class RuleEvaluation:
    """Explainable result of evaluating one rule."""

    entity_id: str
    version: str
    scope: RuleScope
    truth: TruthValue
    outcome: RuleOutcome
    blocking: bool
    needs_input: bool
    action: str
    eval_tree: EvalNode
    missing_vars: tuple[str, ...]
    error_detail: str | None = None


@dataclass(frozen=True, slots=True)
class ComplianceReport:
    """Aggregated fail-closed compliance verdict across a set of rules."""

    verdict: ComplianceVerdict
    evaluations: tuple[RuleEvaluation, ...]
    missing_vars: tuple[str, ...]
    failed_rule_ids: tuple[str, ...]
    inconclusive_rule_ids: tuple[str, ...]
    error_rule_ids: tuple[str, ...]


def evaluate_rule(
    rule: RuleSpec,
    facts: Mapping[str, Any],
    vocab: StateVocabulary | None = None,
) -> RuleEvaluation:
    """Evaluate a RuleSpec deterministically and apply its on_unknown policy."""
    tree = evaluate_predicate(rule.predicate, facts, vocab=vocab)
    truth = tree.truth

    if truth is TruthValue.TRUE:
        return RuleEvaluation(
            entity_id=rule.entity_id,
            version=rule.version,
            scope=rule.scope,
            truth=truth,
            outcome=RuleOutcome.SATISFIED,
            blocking=False,
            needs_input=False,
            action=rule.on_true,
            eval_tree=tree,
            missing_vars=tree.missing_vars,
        )

    if truth is TruthValue.FALSE:
        is_blocking = (rule.severity in (Severity.ERROR, Severity.BLOCK)) or (
            rule.scope in FAIL_CLOSED_SCOPES
        )
        return RuleEvaluation(
            entity_id=rule.entity_id,
            version=rule.version,
            scope=rule.scope,
            truth=truth,
            outcome=RuleOutcome.VIOLATED,
            blocking=is_blocking,
            needs_input=False,
            action=rule.on_false,
            eval_tree=tree,
            missing_vars=tree.missing_vars,
        )

    if truth is TruthValue.UNKNOWN:
        policy = rule.on_unknown
        if policy is OnUnknownPolicy.BLOCK:
            outcome = RuleOutcome.BLOCKED
            blocking = True
            needs_input = False
        elif policy is OnUnknownPolicy.ASK:
            outcome = RuleOutcome.ASK
            blocking = True
            needs_input = True
        elif policy is OnUnknownPolicy.WARN:
            outcome = RuleOutcome.WARN
            blocking = False
            needs_input = False
        else:
            outcome = RuleOutcome.IGNORED
            blocking = False
            needs_input = False

        return RuleEvaluation(
            entity_id=rule.entity_id,
            version=rule.version,
            scope=rule.scope,
            truth=truth,
            outcome=outcome,
            blocking=blocking,
            needs_input=needs_input,
            action=policy.value,
            eval_tree=tree,
            missing_vars=tree.missing_vars,
        )

    # TruthValue.ERROR is always blocking and never degraded to unknown.
    return RuleEvaluation(
        entity_id=rule.entity_id,
        version=rule.version,
        scope=rule.scope,
        truth=TruthValue.ERROR,
        outcome=RuleOutcome.ERROR,
        blocking=True,
        needs_input=False,
        action="error",
        eval_tree=tree,
        missing_vars=tree.missing_vars,
        error_detail=tree.error_detail,
    )


def evaluate_compliance(
    rules: Sequence[RuleSpec],
    facts: Mapping[str, Any],
    vocab: StateVocabulary | None = None,
) -> ComplianceReport:
    """Evaluate a compliance rule set under strict fail-closed semantics.

    - Empty rule sets return INCONCLUSIVE (never PASS).
    - Any FALSE or ERROR rule produces FAIL.
    - Any UNKNOWN rule (without FALSE/ERROR) produces INCONCLUSIVE.
    - PASS is returned only when all rules evaluate to TRUE.
    """
    evaluations = tuple(evaluate_rule(rule, facts, vocab=vocab) for rule in rules)
    missing: set[str] = set()
    failed: list[str] = []
    inconclusive: list[str] = []
    errored: list[str] = []

    for ev in evaluations:
        missing.update(ev.missing_vars)
        if ev.truth is TruthValue.FALSE:
            failed.append(ev.entity_id)
        elif ev.truth is TruthValue.ERROR:
            errored.append(ev.entity_id)
        elif ev.truth is TruthValue.UNKNOWN:
            inconclusive.append(ev.entity_id)

    if not evaluations:
        verdict = ComplianceVerdict.INCONCLUSIVE
    elif failed or errored:
        verdict = ComplianceVerdict.FAIL
    elif inconclusive:
        verdict = ComplianceVerdict.INCONCLUSIVE
    else:
        verdict = ComplianceVerdict.PASS

    return ComplianceReport(
        verdict=verdict,
        evaluations=evaluations,
        missing_vars=tuple(sorted(missing)),
        failed_rule_ids=tuple(failed),
        inconclusive_rule_ids=tuple(inconclusive),
        error_rule_ids=tuple(errored),
    )
