"""Deliberation over decision points (ADR 0008). Pure and deterministic.

A *decision point* is authored knowledge: a predicate over observed facts, the application
actions it gates, and the options available when the predicate holds. This module has no
knowledge of any particular phenomenon; adding a new one is a publication, not a code change.

Naming convention: a fact named ``finding.<tool>.<path>`` is produced by the application tool
``<tool>``. It lets an unresolved predicate name the observation that would resolve it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from metron_csk.logic.ast import ValidationIssue, validate_predicate_against_vocabulary
from metron_csk.logic.evaluator import evaluate_predicate
from metron_csk.logic.types import TruthValue
from metron_csk.logic.vocabulary import StateVocabulary

FINDING_PREFIX = "finding."
DECIDERS = ("agent", "user")
ACTORS = ("agent", "user")


class InvalidResolutionError(ValueError):
    """A resolution names an option that the decision point does not offer."""


@dataclass(frozen=True)
class DecisionPoint:
    entity_id: str
    label: str
    spec: Mapping[str, Any]
    reveal_evidence: bool = True


def validate_deliberation(
    spec: Mapping[str, Any], vocab: StateVocabulary, path: str = "$.deliberation"
) -> list[ValidationIssue]:
    """Publication-time validation of a ``deliberation`` block."""
    issues: list[ValidationIssue] = []

    def issue(field: str, code: str, message: str) -> None:
        issues.append(ValidationIssue(path=f"{path}.{field}", code=code, message=message))

    before = spec.get("before")
    if not isinstance(before, list) or not before or not all(isinstance(x, str) and x for x in before):
        issue("before", "invalid_before", "'before' must list at least one application tool name")
    if spec.get("decider") not in DECIDERS:
        issue("decider", "invalid_decider", f"'decider' must be one of {list(DECIDERS)}")
    if not isinstance(spec.get("question"), str) or not spec.get("question"):
        issue("question", "invalid_question", "'question' must be a non-empty string")

    options = spec.get("options")
    ids: list[str] = []
    if not isinstance(options, list) or not options:
        issue("options", "invalid_options", "'options' must list at least one option")
    else:
        for i, opt in enumerate(options):
            if not isinstance(opt, Mapping) or not opt.get("id") or not opt.get("label"):
                issue(f"options[{i}]", "invalid_option", "an option needs 'id' and 'label'")
                continue
            if opt.get("actor") not in ACTORS:
                issue(f"options[{i}].actor", "invalid_actor", f"'actor' must be one of {list(ACTORS)}")
            if not isinstance(opt.get("arguments", {}), Mapping):
                issue(f"options[{i}].arguments", "invalid_arguments", "'arguments' must be an object")
            if opt["id"] in ids:
                issue(f"options[{i}].id", "duplicate_option", f"duplicate option id {opt['id']!r}")
            ids.append(str(opt["id"]))
    recommended = spec.get("recommended")
    if recommended is not None and recommended not in ids:
        issue("recommended", "invalid_recommended", f"{recommended!r} is not one of the option ids")
    delegable = spec.get("delegable", False)
    if not isinstance(delegable, bool):
        issue("delegable", "invalid_delegable", "'delegable' must be a boolean")
    elif delegable and isinstance(options, list):
        chosen = next(
            (o for o in options if isinstance(o, Mapping) and o.get("id") == recommended), None
        )
        if chosen is None or chosen.get("actor") != "agent":
            issue(
                "delegable",
                "invalid_delegable",
                "a delegable decision needs a recommended option that the agent can carry out",
            )

    issues.extend(validate_predicate_against_vocabulary(spec.get("when"), vocab, path=f"{path}.when"))
    return issues


def _predicate_vars(node: Any) -> list[str]:
    found: set[str] = set()
    stack = [node]
    while stack:
        cur = stack.pop()
        if isinstance(cur, Mapping):
            if isinstance(cur.get("var"), str):
                found.add(cur["var"])
            stack.extend(cur.values())
        elif isinstance(cur, (list, tuple)):
            stack.extend(cur)
    return sorted(found)


def _producers(var_names: Iterable[str]) -> set[str]:
    out: set[str] = set()
    for name in var_names:
        parts = name.split(".")
        if name.startswith(FINDING_PREFIX) and len(parts) >= 3:
            out.add(parts[1])
    return out


def deliberate(
    points: Iterable[DecisionPoint],
    *,
    action: str,
    facts: Mapping[str, Any],
    vocab: StateVocabulary,
    resolutions: Mapping[str, str] | None = None,
    autonomous: bool = False,
) -> dict[str, Any]:
    """Decide whether ``action`` may run now, given ``facts`` and the answers received so far.

    Verdicts, by precedence: ``error``, ``stop``, ``observe``, ``ask``, ``choose``, ``proceed``.

    With ``autonomous`` (the user asked not to be interrupted), an unanswered point that the
    knowledge marks as ``delegable`` is resolved with its recommended option. An explicit answer
    always takes precedence, and points that are not delegable are still asked.
    """
    answers = dict(resolutions or {})
    decisions: list[dict[str, Any]] = []
    applied: list[dict[str, str]] = []
    arguments: dict[str, Any] = {}
    observe: set[str] = set()
    errors: list[str] = []
    stopped = False

    for point in sorted(points, key=lambda p: p.entity_id):
        spec = point.spec
        if action not in spec["before"]:
            continue
        result = evaluate_predicate(spec["when"], facts, vocab)
        if result.truth is TruthValue.FALSE:
            continue
        if result.truth is TruthValue.ERROR:
            errors.append(f"{point.entity_id}: the activation condition could not be evaluated")
            continue
        if result.truth is TruthValue.UNKNOWN:
            missing = [v for v in _predicate_vars(spec["when"]) if v not in facts]
            observe |= _producers(missing)
            continue

        options = {str(o["id"]): o for o in spec["options"]}
        answer = answers.get(point.entity_id)
        delegated = answer is None and autonomous and bool(spec.get("delegable", False))
        if delegated:
            answer = str(spec["recommended"])
        if answer is None:
            evidence = {v: facts[v] for v in _predicate_vars(spec["when"]) if v in facts}
            decisions.append(
                {
                    "decision_id": point.entity_id,
                    "label": point.label,
                    "decider": spec["decider"],
                    "question": spec["question"],
                    "rationale": spec.get("rationale"),
                    "recommended": spec.get("recommended"),
                    "delegable": bool(spec.get("delegable", False)),
                    "evidence": evidence if point.reveal_evidence else {},
                    "options": [
                        {"id": str(o["id"]), "label": o["label"], "actor": o["actor"]}
                        for o in spec["options"]
                    ],
                }
            )
            continue
        if answer not in options:
            raise InvalidResolutionError(
                f"{answer!r} is not an option of {point.entity_id}; valid: {sorted(options)}"
            )
        chosen = options[answer]
        applied.append(
            {
                "decision_id": point.entity_id,
                "label": point.label,
                "option_id": answer,
                "option_label": str(chosen["label"]),
                "decided_by": "delegation" if delegated else "answer",
            }
        )
        stopped = stopped or chosen["actor"] == "user"
        for key, value in (chosen.get("arguments") or {}).items():
            if key in arguments and arguments[key] != value:
                errors.append(f"{point.entity_id}: the chosen options disagree on argument {key!r}")
            arguments[key] = value

    if errors:
        verdict = "error"
    elif stopped:
        verdict = "stop"
    elif observe:
        verdict = "observe"
    elif any(d["decider"] == "user" for d in decisions):
        verdict = "ask"
    elif decisions:
        verdict = "choose"
    else:
        verdict = "proceed"
    return {
        "verdict": verdict,
        "action": action,
        "decisions": decisions,
        "applied": applied,
        "arguments": arguments,
        "observe": sorted(observe),
        "errors": errors,
    }
