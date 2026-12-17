"""Deliberation over decision points (ADR 0008, ADR 0010). Pure and deterministic.

A *decision point* is authored knowledge: a predicate over observed facts, the application
actions it gates, and the options available when the predicate holds. This module has no
knowledge of any particular phenomenon; adding a new one is a publication, not a code change.

Naming convention: a fact named ``finding.<tool>.<path>`` is produced by the application tool
``<tool>``. It lets an unresolved predicate name the observation that would resolve it.

A point may list under ``show`` the facts that accompany its question, and an option argument
written as ``{"fact": <var_name>}`` takes the value of that fact when the option is applied.
Facts named ``finding.request.<tool>.<path>`` describe the call about to run and come with it;
a point that needs them does not apply when the application does not supply them.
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
# Facts the application states about the call that is about to run. No tool produces them.
REQUEST_PREFIX = "finding.request."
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


def _fact_reference(value: Any) -> str | None:
    """Name of the fact an option argument takes its value from, if it is such a reference."""
    if isinstance(value, Mapping) and set(value) == {"fact"}:
        return str(value["fact"])
    return None


_JSON_TYPES = (
    (bool, "boolean"),
    (int, "integer"),
    (float, "number"),
    (str, "string"),
    (list, "array"),
    (Mapping, "object"),
    (type(None), "null"),
)


def _json_type(value: Any) -> str:
    return next(name for kind, name in _JSON_TYPES if isinstance(value, kind))


def _contract_issues(
    contract: Mapping[str, Any], before: list[str], options: list[Any]
) -> list[tuple[str, str, str]]:
    """(field, code, message) for each tool, argument or value the application does not offer."""
    found: list[tuple[str, str, str]] = []
    tools = [t for t in before if isinstance(t, str)]
    for tool in tools:
        if tool not in contract:
            found.append(("before", "unknown_tool", f"the application has no tool {tool!r}"))
    known = [t for t in tools if t in contract]
    for i, opt in enumerate(options):
        arguments = opt.get("arguments") if isinstance(opt, Mapping) else None
        if not isinstance(arguments, Mapping):
            continue
        for key, value in arguments.items():
            where = f"options[{i}].arguments.{key}"
            for tool in known:
                spec = contract[tool]["params"].get(key)
                if spec is None:
                    found.append((where, "unknown_argument", f"{tool!r} has no parameter {key!r}"))
                    continue
                if _fact_reference(value) is not None:
                    continue  # the value is a fact: only known when the decision is taken
                types, allowed = spec.get("types") or [], spec.get("enum")
                kind = _json_type(value)
                if types and kind not in types and not (kind == "integer" and "number" in types):
                    message = f"{tool!r}.{key} takes {types}, not {kind}"
                    found.append((where, "invalid_argument_type", message))
                elif allowed is not None and not isinstance(value, list) and value not in allowed:
                    message = f"{tool!r}.{key} accepts {allowed}, not {value!r}"
                    found.append((where, "invalid_argument_value", message))
    return found


def validate_deliberation(
    spec: Mapping[str, Any],
    vocab: StateVocabulary,
    path: str = "$.deliberation",
    *,
    contract: Mapping[str, Any] | None = None,
) -> list[ValidationIssue]:
    """Publication-time validation of a ``deliberation`` block.

    ``contract`` is the tool contract of the application (tool -> ``{"params": ...}``). When given,
    the tools in ``before`` and the arguments the options set are checked against it.
    """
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
            arguments = opt.get("arguments", {})
            if not isinstance(arguments, Mapping):
                issue(f"options[{i}].arguments", "invalid_arguments", "'arguments' must be an object")
            else:
                for key, value in arguments.items():
                    ref = _fact_reference(value)
                    if ref is not None and ref not in vocab:
                        issue(
                            f"options[{i}].arguments.{key}",
                            "unknown_variable",
                            f"{ref!r} is not in the state vocabulary",
                        )
            if opt["id"] in ids:
                issue(f"options[{i}].id", "duplicate_option", f"duplicate option id {opt['id']!r}")
            ids.append(str(opt["id"]))
    if contract is not None and isinstance(before, list) and isinstance(options, list):
        for field, code, message in _contract_issues(contract, before, options):
            issue(field, code, message)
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

    show = spec.get("show", [])
    if not isinstance(show, list):
        issue("show", "invalid_show", "'show' must be a list of {var, label}")
    else:
        for i, item in enumerate(show):
            if not (
                isinstance(item, Mapping)
                and isinstance(item.get("var"), str)
                and isinstance(item.get("label"), str)
                and item["label"]
            ):
                issue(f"show[{i}]", "invalid_show", "an item of 'show' needs 'var' and 'label'")
            elif item["var"] not in vocab:
                issue(f"show[{i}].var", "unknown_variable", f"{item['var']!r} is not in the state vocabulary")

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
    applied: list[dict[str, Any]] = []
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
            if any(v.startswith(REQUEST_PREFIX) for v in missing):
                continue  # the application does not describe this call: the point does not apply
            observe |= _producers(missing)
            continue

        options = {str(o["id"]): o for o in spec["options"]}
        answer = answers.get(point.entity_id)
        delegated = answer is None and autonomous and bool(spec.get("delegable", False))
        if delegated:
            answer = str(spec["recommended"])
        if answer is None:
            evidence = {v: facts[v] for v in _predicate_vars(spec["when"]) if v in facts}
            context = [
                {"var": item["var"], "label": item["label"], "value": facts[item["var"]]}
                for item in spec.get("show") or []
                if item["var"] in facts
            ]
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
                    "context": context if point.reveal_evidence else [],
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
                # What was on the table, so that a trace can record the alternatives not taken (ADR 0012).
                "decider": spec["decider"],
                "options_offered": [str(o["id"]) for o in spec["options"]],
                "recommended": spec.get("recommended"),
                "evidence": {v: facts[v] for v in _predicate_vars(spec["when"]) if v in facts}
                if point.reveal_evidence
                else {},
            }
        )
        stopped = stopped or chosen["actor"] == "user"
        for key, value in (chosen.get("arguments") or {}).items():
            ref = _fact_reference(value)
            if ref is not None:
                if ref not in facts:
                    errors.append(
                        f"{point.entity_id}: argument {key!r} takes its value from {ref}, "
                        "which has not been observed"
                    )
                    continue
                value = facts[ref]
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
