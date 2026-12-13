"""Typed state effects and deterministic step/plan simulator (design §7.2)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from metron_csk.logic.ast import ValidationIssue
from metron_csk.logic.evaluator import EvalNode, evaluate_predicate
from metron_csk.logic.rules import RuleEvaluation, RuleSpec, evaluate_rule
from metron_csk.logic.types import TruthValue
from metron_csk.logic.vocabulary import VAR_NAME_RE, StateVocabulary, check_value_matches_type


@dataclass(frozen=True, slots=True)
class SetEffect:
    """Typed assignment effect: {"var": "<name>", "set": <value>}."""

    var: str
    value: Any

    def __post_init__(self) -> None:
        if not VAR_NAME_RE.match(self.var):
            raise ValueError(f"Invalid effect variable name {self.var!r}")


@dataclass(frozen=True, slots=True)
class ClearEffect:
    """Typed clear effect: {"var": "<name>", "clear": true}."""

    var: str

    def __post_init__(self) -> None:
        if not VAR_NAME_RE.match(self.var):
            raise ValueError(f"Invalid effect variable name {self.var!r}")


Effect = SetEffect | ClearEffect


def parse_effect(raw: Mapping[str, Any]) -> Effect:
    """Parse a JSON dict into a typed SetEffect or ClearEffect."""
    if not isinstance(raw, Mapping):
        raise TypeError(f"Effect must be a mapping, got {type(raw).__name__}")
    var = raw.get("var")
    if not isinstance(var, str) or not VAR_NAME_RE.match(var):
        raise ValueError(f"Invalid effect variable name {var!r}")

    keys = set(raw.keys())
    if keys == {"var", "set"}:
        return SetEffect(var=var, value=raw["set"])
    if keys == {"var", "clear"} and raw["clear"] is True:
        return ClearEffect(var=var)
    raise ValueError(f"Invalid effect shape {dict(raw)!r}; expected {{var, set}} or {{var, clear: true}}")


def validate_effect_against_vocabulary(
    effect: Effect | Mapping[str, Any],
    vocab: StateVocabulary,
    path: str = "$",
) -> list[ValidationIssue]:
    """Validate an effect against the declared state vocabulary."""
    if isinstance(effect, Mapping):
        try:
            parsed = parse_effect(effect)
        except (TypeError, ValueError) as exc:
            return [ValidationIssue(path=path, code="invalid_effect", message=str(exc))]
    else:
        parsed = effect

    var_decl = vocab.get(parsed.var)
    if var_decl is None:
        return [
            ValidationIssue(
                path=f"{path}.var",
                code="unknown_variable",
                message=f"State variable '{parsed.var}' is not declared in state_vars",
            )
        ]

    if isinstance(parsed, SetEffect):
        if parsed.value is None:
            return [
                ValidationIssue(
                    path=f"{path}.set",
                    code="null_assignment",
                    message="Use ClearEffect ({var, clear: true}) instead of setting null",
                )
            ]
        err = check_value_matches_type(var_decl, parsed.value)
        if err is not None:
            return [ValidationIssue(path=f"{path}.set", code="type_or_domain_mismatch", message=err)]

    return []


def _set_fact(state: dict[str, Any], var_name: str, value: Any) -> None:
    if "." not in var_name:
        state[var_name] = deepcopy(value)
        return

    parts = var_name.split(".")
    if parts[0] in state and isinstance(state[parts[0]], dict):
        cursor = state[parts[0]]
        for seg in parts[1:-1]:
            nxt = cursor.get(seg)
            if not isinstance(nxt, dict):
                cursor = {}
                break
            cursor = nxt
        else:
            cursor[parts[-1]] = deepcopy(value)
            state.pop(var_name, None)
            return
    state[var_name] = deepcopy(value)


def _clear_fact(state: dict[str, Any], var_name: str) -> None:
    state.pop(var_name, None)
    if "." in var_name:
        parts = var_name.split(".")
        cursor: Any = state
        for seg in parts[:-1]:
            if isinstance(cursor, dict) and seg in cursor:
                cursor = cursor[seg]
            else:
                return
        if isinstance(cursor, dict):
            cursor.pop(parts[-1], None)


def apply_effects(
    facts: Mapping[str, Any],
    effects: Sequence[Effect | Mapping[str, Any]],
    vocab: StateVocabulary | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Apply typed effects to a copy of facts, returning (next_facts, errors)."""
    next_state: dict[str, Any] = deepcopy(dict(facts))
    errors: list[str] = []

    for idx, raw_eff in enumerate(effects):
        if isinstance(raw_eff, Mapping):
            try:
                eff = parse_effect(raw_eff)
            except (TypeError, ValueError) as exc:
                errors.append(f"effects[{idx}]: {exc}")
                continue
        else:
            eff = raw_eff

        if vocab is not None:
            issues = validate_effect_against_vocabulary(eff, vocab, path=f"effects[{idx}]")
            if issues:
                errors.extend(f"{issue.path}: {issue.message}" for issue in issues)
                continue

        if isinstance(eff, SetEffect):
            _set_fact(next_state, eff.var, eff.value)
        else:
            _clear_fact(next_state, eff.var)

    return next_state, errors


class StepStatus(StrEnum):
    """Simulation status of a single procedure step."""

    APPLIED = "applied"
    SKIPPED_BY_GUARD = "skipped_by_guard"
    BLOCKED = "blocked"
    NEEDS_INPUT = "needs_input"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class SimulatedStep:
    """Step specification for pre-execution effect simulation."""

    step_id: str
    guard: Mapping[str, Any] | None = None
    rules: tuple[RuleSpec, ...] = ()
    effects: tuple[Effect, ...] = ()
    acceptance: Mapping[str, Any] | None = None
    optional: bool = False


@dataclass(frozen=True, slots=True)
class StepSimulation:
    """Trace of simulating one step."""

    step_id: str
    status: StepStatus
    guard_eval: EvalNode | None
    rule_evaluations: tuple[RuleEvaluation, ...]
    acceptance_eval: EvalNode | None
    missing_vars: tuple[str, ...]
    error_detail: str | None = None


@dataclass(frozen=True, slots=True)
class SimulationResult:
    """Full trace and final state of simulating a sequence of steps."""

    completed: bool
    blocked_at: str | None
    final_facts: dict[str, Any]
    steps: tuple[StepSimulation, ...]
    missing_vars: tuple[str, ...]


def simulate_steps(
    initial_facts: Mapping[str, Any],
    steps: Sequence[SimulatedStep],
    vocab: StateVocabulary,
    global_rules: Sequence[RuleSpec] = (),
) -> SimulationResult:
    """Propagate effects across steps deterministically and detect blocks/missing context."""
    state: dict[str, Any] = deepcopy(dict(initial_facts))
    traces: list[StepSimulation] = []
    all_missing: set[str] = set()

    for step in steps:
        guard_eval: EvalNode | None = None
        if step.guard is not None:
            guard_eval = evaluate_predicate(step.guard, state, vocab=vocab)
            all_missing.update(guard_eval.missing_vars)
            if guard_eval.truth is TruthValue.ERROR:
                traces.append(
                    StepSimulation(
                        step_id=step.step_id,
                        status=StepStatus.ERROR,
                        guard_eval=guard_eval,
                        rule_evaluations=(),
                        acceptance_eval=None,
                        missing_vars=guard_eval.missing_vars,
                        error_detail=guard_eval.error_detail,
                    )
                )
                return SimulationResult(
                    completed=False,
                    blocked_at=step.step_id,
                    final_facts=state,
                    steps=tuple(traces),
                    missing_vars=tuple(sorted(all_missing)),
                )
            if guard_eval.truth is TruthValue.UNKNOWN:
                traces.append(
                    StepSimulation(
                        step_id=step.step_id,
                        status=StepStatus.NEEDS_INPUT,
                        guard_eval=guard_eval,
                        rule_evaluations=(),
                        acceptance_eval=None,
                        missing_vars=guard_eval.missing_vars,
                    )
                )
                return SimulationResult(
                    completed=False,
                    blocked_at=step.step_id,
                    final_facts=state,
                    steps=tuple(traces),
                    missing_vars=tuple(sorted(all_missing)),
                )
            if guard_eval.truth is TruthValue.FALSE:
                if step.optional:
                    traces.append(
                        StepSimulation(
                            step_id=step.step_id,
                            status=StepStatus.SKIPPED_BY_GUARD,
                            guard_eval=guard_eval,
                            rule_evaluations=(),
                            acceptance_eval=None,
                            missing_vars=(),
                        )
                    )
                    continue
                traces.append(
                    StepSimulation(
                        step_id=step.step_id,
                        status=StepStatus.BLOCKED,
                        guard_eval=guard_eval,
                        rule_evaluations=(),
                        acceptance_eval=None,
                        missing_vars=(),
                    )
                )
                return SimulationResult(
                    completed=False,
                    blocked_at=step.step_id,
                    final_facts=state,
                    steps=tuple(traces),
                    missing_vars=tuple(sorted(all_missing)),
                )

        rule_evals = tuple(
            evaluate_rule(rule, state, vocab=vocab) for rule in (*global_rules, *step.rules)
        )
        step_missing: set[str] = set()
        for ev in rule_evals:
            step_missing.update(ev.missing_vars)
            all_missing.update(ev.missing_vars)

        error_eval = next((ev for ev in rule_evals if ev.truth is TruthValue.ERROR), None)
        if error_eval is not None:
            traces.append(
                StepSimulation(
                    step_id=step.step_id,
                    status=StepStatus.ERROR,
                    guard_eval=guard_eval,
                    rule_evaluations=rule_evals,
                    acceptance_eval=None,
                    missing_vars=tuple(sorted(step_missing)),
                    error_detail=error_eval.error_detail,
                )
            )
            return SimulationResult(
                completed=False,
                blocked_at=step.step_id,
                final_facts=state,
                steps=tuple(traces),
                missing_vars=tuple(sorted(all_missing)),
            )

        blocking_evals = [ev for ev in rule_evals if ev.blocking]
        if blocking_evals:
            needs_only_input = all(ev.needs_input for ev in blocking_evals)
            traces.append(
                StepSimulation(
                    step_id=step.step_id,
                    status=StepStatus.NEEDS_INPUT if needs_only_input else StepStatus.BLOCKED,
                    guard_eval=guard_eval,
                    rule_evaluations=rule_evals,
                    acceptance_eval=None,
                    missing_vars=tuple(sorted(step_missing)),
                )
            )
            return SimulationResult(
                completed=False,
                blocked_at=step.step_id,
                final_facts=state,
                steps=tuple(traces),
                missing_vars=tuple(sorted(all_missing)),
            )

        next_state, effect_errors = apply_effects(state, step.effects, vocab=vocab)
        if effect_errors:
            traces.append(
                StepSimulation(
                    step_id=step.step_id,
                    status=StepStatus.ERROR,
                    guard_eval=guard_eval,
                    rule_evaluations=rule_evals,
                    acceptance_eval=None,
                    missing_vars=tuple(sorted(step_missing)),
                    error_detail="; ".join(effect_errors),
                )
            )
            return SimulationResult(
                completed=False,
                blocked_at=step.step_id,
                final_facts=state,
                steps=tuple(traces),
                missing_vars=tuple(sorted(all_missing)),
            )

        state = next_state
        acceptance_eval: EvalNode | None = None
        if step.acceptance is not None:
            acceptance_eval = evaluate_predicate(step.acceptance, state, vocab=vocab)
            all_missing.update(acceptance_eval.missing_vars)
            step_missing.update(acceptance_eval.missing_vars)
            if acceptance_eval.truth is TruthValue.ERROR:
                traces.append(
                    StepSimulation(
                        step_id=step.step_id,
                        status=StepStatus.ERROR,
                        guard_eval=guard_eval,
                        rule_evaluations=rule_evals,
                        acceptance_eval=acceptance_eval,
                        missing_vars=tuple(sorted(step_missing)),
                        error_detail=acceptance_eval.error_detail,
                    )
                )
                return SimulationResult(
                    completed=False,
                    blocked_at=step.step_id,
                    final_facts=state,
                    steps=tuple(traces),
                    missing_vars=tuple(sorted(all_missing)),
                )
            if acceptance_eval.truth is TruthValue.FALSE:
                traces.append(
                    StepSimulation(
                        step_id=step.step_id,
                        status=StepStatus.BLOCKED,
                        guard_eval=guard_eval,
                        rule_evaluations=rule_evals,
                        acceptance_eval=acceptance_eval,
                        missing_vars=tuple(sorted(step_missing)),
                    )
                )
                return SimulationResult(
                    completed=False,
                    blocked_at=step.step_id,
                    final_facts=state,
                    steps=tuple(traces),
                    missing_vars=tuple(sorted(all_missing)),
                )

        traces.append(
            StepSimulation(
                step_id=step.step_id,
                status=StepStatus.APPLIED,
                guard_eval=guard_eval,
                rule_evaluations=rule_evals,
                acceptance_eval=acceptance_eval,
                missing_vars=tuple(sorted(step_missing)),
            )
        )

    return SimulationResult(
        completed=True,
        blocked_at=None,
        final_facts=state,
        steps=tuple(traces),
        missing_vars=tuple(sorted(all_missing)),
    )
