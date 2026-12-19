"""Acting by task refinement (ADR 0018). Pure and deterministic.

A *domain* is authored data::

    observers: {<var>: <command>}                 # how to observe a missing fact
    commands:  {<command>: {invalidates: [<var>]}}
    tasks:
      <task>:
        done: <predicate>                         # observable condition; required
        methods:
          - id: <str>
            when: <predicate>                     # optional applicability
            max_attempts: 1
            steps: [{do: <command>, args: {}}, {task: <task>},
                  {ask: <var>, question: <str>, show: [{var: <var>, label: <str>}]}]

``start`` and ``advance`` return ``{"state", "order"}``. The state is JSON data owned by the caller; the order
is what has to happen next (``command``, ``ask``) or how the run ended (``done``, ``failed``, ``error``).
This module knows no phenomenon: adding knowledge is a publication, not a code change.

``state["log"]`` holds one entry per method tried: its executed commands and how it ended (``completed``,
``failed``, ``abandoned`` or still open), so that the caller can record the experience.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from copy import deepcopy
from typing import Any

from metron_csk.logic.ast import extract_predicate_vars, validate_predicate_against_vocabulary
from metron_csk.logic.evaluator import evaluate_predicate
from metron_csk.logic.types import TruthValue
from metron_csk.logic.vocabulary import StateVocabulary

State = dict[str, Any]
Order = dict[str, Any]
STEP_KINDS = ("do", "task", "ask")


def validate_domain(domain: Mapping[str, Any], vocab: StateVocabulary) -> list[str]:
    """Problems that make a domain unpublishable; empty when it is sound."""
    issues: list[str] = []
    tasks = domain.get("tasks") or {}
    if not tasks:
        issues.append("domain has no tasks")

    def check_var(name: Any, where: str) -> None:
        if name not in vocab:
            issues.append(f"{where}: unknown state variable {name!r}")

    def check_predicate(predicate: Any, where: str) -> None:
        found = validate_predicate_against_vocabulary(predicate, vocab)
        issues.extend(f"{where}: {i.message}" for i in found)

    for var in domain.get("observers") or {}:
        check_var(var, "observers")
    for command, spec in (domain.get("commands") or {}).items():
        for var in spec.get("invalidates") or []:
            check_var(var, f"command {command}")
    for name, task in tasks.items():
        if "done" not in task:
            issues.append(f"task {name}: missing 'done' condition")
        else:
            check_predicate(task["done"], f"task {name}.done")
        methods = task.get("methods") or []
        if not methods:
            issues.append(f"task {name}: no methods")
        ids = [m.get("id") for m in methods]
        if len(ids) != len(set(ids)) or None in ids:
            issues.append(f"task {name}: method ids must be present and unique")
        for method in methods:
            where = f"task {name}, method {method.get('id')}"
            if "when" in method:
                check_predicate(method["when"], f"{where}.when")
            attempts = method.get("max_attempts", 1)
            if not isinstance(attempts, int) or isinstance(attempts, bool) or attempts < 1:
                issues.append(f"{where}: max_attempts must be a positive integer")
            for step in method.get("steps") or [{}]:
                kinds = [k for k in STEP_KINDS if k in step]
                if len(kinds) != 1:
                    issues.append(f"{where}: each step needs exactly one of {STEP_KINDS}")
                elif kinds[0] == "task" and step["task"] not in tasks:
                    issues.append(f"{where}: unknown task {step['task']!r}")
                elif kinds[0] == "ask":
                    check_var(step["ask"], where)
                    for shown in step.get("show") or []:
                        check_var(shown.get("var"), f"{where}.show")
    return issues


def start(
    domain: Mapping[str, Any],
    vocab: StateVocabulary,
    goal: str,
    facts: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Begin a run for ``goal`` and return the first order."""
    if goal not in domain["tasks"]:
        raise ValueError(f"Unknown task {goal!r}")
    state: State = {"goal": goal, "facts": {}, "trail": [], "log": []}
    _restart(state)
    _record(state, vocab, facts or {})
    return _decide(domain, vocab, state)


def advance(
    domain: Mapping[str, Any],
    vocab: StateVocabulary,
    state: Mapping[str, Any],
    event: Mapping[str, Any],
) -> dict[str, Any]:
    """Apply what happened and return the next order. ``state`` is not modified.

    Events: ``{"type": "result", "ok": bool, "facts": {}}`` after a command,
    ``{"type": "answer", "value": ...}`` after a question, and
    ``{"type": "external_change", "facts": {}, "invalidates": []}`` at any time.
    """
    new: State = deepcopy(dict(state))
    kind = event.get("type")
    pending = new.get("pending")
    if kind == "external_change":
        _invalidate(new, event.get("invalidates") or [])
        _record(new, vocab, event.get("facts") or {})
        _restart(new)
        new["trail"].append("external change: re-evaluating")
    elif kind == "result" and pending and pending["kind"] == "command":
        command = pending["command"]
        _invalidate(new, ((domain.get("commands") or {}).get(command) or {}).get("invalidates") or [])
        _record(new, vocab, event.get("facts") or {})
        new["pending"] = None
        if not pending["sensing"]:
            frame = new["stack"][-1]
            done_step = {"index": frame["step"], "ok": bool(event.get("ok", True))}
            new["log"][frame["run"]]["steps"].append(done_step)
            if event.get("ok", True):
                new["stack"][-1]["step"] += 1
            else:
                _abandon_method(new, f"command {command} failed")
    elif kind == "answer" and pending and pending["kind"] == "ask":
        var = pending["var"]
        problem = vocab.validate_fact_value(var, event.get("value"))
        if problem is not None:
            return {"state": new, "order": {**pending, "problem": problem}}
        _record(new, vocab, {var: event["value"]})
        new["pending"] = None
        if not pending["sensing"]:
            new["stack"][-1]["step"] += 1
    else:
        raise ValueError(f"Event {kind!r} does not match the pending order {pending and pending['kind']!r}")
    return _decide(domain, vocab, new)


def _close_run(state: State, frame: Mapping[str, Any], result: str) -> None:
    if frame.get("method") is not None:
        state["log"][frame["run"]]["result"] = result


def _restart(state: State) -> None:
    for frame in state.get("stack") or []:
        _close_run(state, frame, "abandoned")
    state.update(stack=[_frame(state["goal"])], used={}, sensed=[], pending=None, status="running")


def _frame(task: str) -> dict[str, Any]:
    return {"task": task, "method": None, "step": 0}


def _record(state: State, vocab: StateVocabulary, facts: Mapping[str, Any]) -> None:
    """Keep only facts of the closed vocabulary; applications report everything they measure."""
    for var, value in facts.items():
        if var not in vocab:
            continue
        if vocab.validate_fact_value(var, value) is None:
            state["facts"][var] = value
        else:
            state["trail"].append(f"fact ignored (wrong type): {var}")


def _invalidate(state: State, variables: Iterable[str]) -> None:
    for var in variables:
        state["facts"].pop(var, None)
        if var in state["sensed"]:
            state["sensed"].remove(var)


def _abandon_method(state: State, reason: str) -> None:
    frame = state["stack"][-1]
    state["trail"].append(f"{frame['task']}/{frame['method']} abandoned: {reason}")
    _close_run(state, frame, "failed")
    frame.update(method=None, step=0)


def _sense(domain: Mapping[str, Any], state: State, predicate: Mapping[str, Any]) -> Order | None:
    """Command that observes one missing fact of ``predicate``, if any has not been tried."""
    observers = domain.get("observers") or {}
    for var in sorted(extract_predicate_vars(predicate)):
        if var not in state["facts"] and var in observers and var not in state["sensed"]:
            state["sensed"].append(var)
            return {"kind": "command", "command": observers[var], "args": {}, "sensing": True}
    return None


def _emit(state: State, order: Order) -> dict[str, Any]:
    if order["kind"] in ("command", "ask"):
        state["pending"] = order
    else:
        for frame in state["stack"]:
            _close_run(state, frame, "abandoned")
        state["status"] = order["kind"]
        state["pending"] = None
    return {"state": state, "order": order}


def _decide(domain: Mapping[str, Any], vocab: StateVocabulary, state: State) -> dict[str, Any]:
    facts = state["facts"]
    reason = "no applicable method"
    # Terminates: every iteration pops a frame, moves a step forward or consumes a bounded attempt.
    while state["stack"]:
        frame = state["stack"][-1]
        name = frame["task"]
        task = domain["tasks"][name]
        if frame["method"] is not None:
            method = next(m for m in task["methods"] if m["id"] == frame["method"])
            if frame["step"] < len(method["steps"]):
                step = method["steps"][frame["step"]]
                if "task" in step:
                    frame["step"] += 1
                    state["stack"].append(_frame(step["task"]))
                    continue
                if "do" in step:
                    order = {"kind": "command", "command": step["do"], "args": dict(step.get("args") or {})}
                    return _emit(state, {**order, "sensing": False})
                if step["ask"] in facts:
                    frame["step"] += 1
                    continue
                ask = {"kind": "ask", "var": step["ask"], "question": step.get("question", step["ask"])}
                # The figures the person needs to decide; what was not observed is left out.
                ask["context"] = [
                    {"var": s["var"], "label": s.get("label", s["var"]), "value": facts[s["var"]]}
                    for s in step.get("show") or []
                    if s["var"] in facts
                ]
                return _emit(state, {**ask, "sensing": False})

        verdict = evaluate_predicate(task["done"], facts, vocab).truth
        if verdict is TruthValue.ERROR:
            return _emit(state, {"kind": "error", "reason": f"{name}: 'done' could not be evaluated"})
        if verdict is TruthValue.UNKNOWN and (sensing := _sense(domain, state, task["done"])):
            return _emit(state, sensing)
        if verdict is TruthValue.TRUE:
            state["trail"].append(f"{name} achieved")
            _close_run(state, frame, "completed")
            state["stack"].pop()
            continue
        if frame["method"] is not None:
            _abandon_method(state, "steps finished without achieving the task")

        chosen = None
        for method in task["methods"]:
            key = f"{name}/{method['id']}"
            if state["used"].get(key, 0) >= method.get("max_attempts", 1):
                continue
            when = method.get("when")
            truth = TruthValue.TRUE if when is None else evaluate_predicate(when, facts, vocab).truth
            if truth is TruthValue.ERROR:
                return _emit(state, {"kind": "error", "reason": f"{key}: 'when' could not be evaluated"})
            if truth is TruthValue.UNKNOWN and (sensing := _sense(domain, state, when)):
                return _emit(state, sensing)
            if truth is TruthValue.TRUE:
                chosen = method
                state["used"][key] = state["used"].get(key, 0) + 1
                state["trail"].append(f"{key} selected")
                break
        if chosen is not None:
            state["log"].append({"task": name, "method": chosen["id"], "steps": [], "result": None})
            frame.update(method=chosen["id"], step=0, run=len(state["log"]) - 1)
            continue

        state["trail"].append(f"{name} failed")
        reason = f"task {name} has no applicable method left"
        state["stack"].pop()
        if state["stack"]:
            _abandon_method(state, f"subtask {name} failed")

    achieved = evaluate_predicate(domain["tasks"][state["goal"]]["done"], facts, vocab).truth
    if achieved is TruthValue.TRUE:
        return _emit(state, {"kind": "done"})
    return _emit(state, {"kind": "failed", "reason": reason})
