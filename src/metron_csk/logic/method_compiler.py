"""Compile published ``GOL``, ``MTH``, ``RUL`` and ``CAP`` entities into an acting domain (ADR 0019).

Pure and deterministic. What the actor cannot walk yet is rejected here, at publication, not at run time.

- A goal is a task, named by its slug; ``achieved_when`` is its condition.
- Its methods are the ``executable`` methods that point to it, by ``(rank, entity_id)``.
- ``{"rule": "RUL-…"}`` inside a predicate stands for the predicate of that rule, and inside
  ``default_args`` for the value of its comparison.
- What a command invalidates is what its capability ``clears``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from copy import deepcopy
from itertools import pairwise
from typing import Any

from metron_csk.logic.actor import validate_domain
from metron_csk.logic.vocabulary import StateVocabulary

Entity = Mapping[str, Any]
_STEP_KINDS = ("capability", "sub_method", "user_gate")
_UNSUPPORTED = ("guard", "acceptance", "on_fail", "optional")


class CompileError(ValueError):
    """The entities cannot be turned into a domain the actor can walk."""

    def __init__(self, issues: list[str]) -> None:
        super().__init__("; ".join(issues))
        self.issues = issues


def _version(entity: Entity) -> tuple[int, ...]:
    return tuple(int(part) for part in str(entity["version"]).split("-")[0].split("."))


def _latest(entities: Iterable[Entity]) -> dict[str, Entity]:
    out: dict[str, Entity] = {}
    for entity in entities:
        entity_id = str(entity["entity_id"])
        current = out.get(entity_id)
        if current is None or _version(entity) > _version(current):
            out[entity_id] = entity
    return out


class _Compiler:
    def __init__(self, entities: Mapping[str, Entity], app_id: str) -> None:
        self.entities = entities
        self.app_id = app_id
        self.issues: list[str] = []
        self.commands: dict[str, dict[str, Any]] = {}

    def rule_predicate(self, rule_id: str, where: str) -> Any:
        rule = self.entities.get(rule_id)
        if rule is None or rule.get("kind") != "rule":
            self.issues.append(f"{where}: unknown rule {rule_id!r}")
            return {}
        return deepcopy(rule["body"]["predicate"])

    def expand(self, node: Any, where: str) -> Any:
        if isinstance(node, Mapping):
            if set(node) == {"rule"}:
                return self.rule_predicate(str(node["rule"]), where)
            return {key: self.expand(value, where) for key, value in node.items()}
        if isinstance(node, list):
            return [self.expand(item, where) for item in node]
        return node

    def argument(self, value: Any, where: str) -> Any:
        if isinstance(value, Mapping) and set(value) == {"rule"}:
            rule = self.entities.get(str(value["rule"])) or {}
            # The value leaves the server inside the order: a protected threshold must not.
            if rule.get("exposure") in ("decision_only", "eval_only"):
                self.issues.append(f"{where}: rule {value['rule']!r} does not expose its value")
                return None
            predicate = self.rule_predicate(str(value["rule"]), where)
            if "value" not in predicate:
                self.issues.append(f"{where}: rule {value['rule']!r} has no single value to pass")
            return predicate.get("value")
        return deepcopy(value)

    def command(self, capability_id: str, where: str) -> str:
        capability = self.entities.get(capability_id)
        if capability is None or capability.get("kind") != "capability":
            self.issues.append(f"{where}: unknown capability {capability_id!r}")
            return ""
        name = str(capability["body"]["tool_name"])
        cleared = [
            str(item["var_name"])
            for item in capability["body"].get("reads_writes") or []
            if item["mode"] == "clears"
        ]
        if cleared:
            self.commands[name] = {"invalidates": cleared}
        return name

    def step(self, step: Mapping[str, Any], tasks: Mapping[str, str], where: str) -> dict[str, Any]:
        where = f"{where}, step {step.get('step_id')}"
        kind = step.get("step_kind")
        for field in _UNSUPPORTED:
            if step.get(field):
                self.issues.append(f"{where}: {field!r} is not executable yet")
        if kind == "capability":
            options = step.get("capability_any_of") or []
            if not options:
                self.issues.append(f"{where}: no capability")
                return {}
            out: dict[str, Any] = {
                "do": self.command(str(options[0]), where),
                "capability": str(options[0]),
                "step_id": str(step["step_id"]),
            }
            # Arguments bound to the user are resolved by the application: Metron never sees them.
            args = {k: self.argument(v, where) for k, v in (step.get("default_args") or {}).items()}
            if args:
                out["args"] = args
            return out
        if kind == "sub_method":
            target = tasks.get(str(step.get("goal_entity")))
            if target is None:
                self.issues.append(f"{where}: unknown goal {step.get('goal_entity')!r}")
            return {"task": target}
        if kind == "user_gate":
            if not step.get("ask_var"):
                self.issues.append(f"{where}: a user gate needs 'ask_var'")
            out = {"ask": step.get("ask_var"), "question": step.get("question") or step.get("intent")}
            if step.get("show"):
                out["show"] = deepcopy(step["show"])
            return out
        self.issues.append(f"{where}: step kind {kind!r} is not executable yet, use one of {_STEP_KINDS}")
        return {}

    def method(self, entity: Entity, tasks: Mapping[str, str]) -> dict[str, Any]:
        where = str(entity["entity_id"])
        body = entity["body"]
        steps = body["steps"]
        order = [s.get("step_id") for s in steps]
        consecutive = set(pairwise(order))
        for edge in body.get("edges") or []:
            if edge["edge_kind"] != "seq" or (edge["src_step"], edge["dst_step"]) not in consecutive:
                self.issues.append(f"{where}: only sequential edges in step order are executable")
        out: dict[str, Any] = {
            "id": str(entity["slug"]),
            "entity_id": where,
            "version": str(entity["version"]),
            "max_attempts": body.get("max_attempts", 1),
            "steps": [self.step(s, tasks, where) for s in steps],
        }
        # An empty applicability means the method always applies.
        if body.get("applicability"):
            out["when"] = self.expand(body["applicability"], where)
        if body.get("exclusions"):
            self.issues.append(f"{where}: 'exclusions' are not executable yet")
        return out


def compile_domain(
    entities: Iterable[Entity],
    vocab: StateVocabulary,
    *,
    app_id: str,
    goal: str,
) -> dict[str, Any]:
    """Domain for ``goal`` (slug) of ``app_id``, with every goal it reaches. Raises :class:`CompileError`."""
    latest = _latest(entities)
    compiler = _Compiler(latest, app_id)
    goals = {
        entity_id: entity
        for entity_id, entity in latest.items()
        if entity.get("kind") == "goal" and app_id in entity.get("app_ids", [])
    }
    slugs = {entity_id: str(entity["slug"]) for entity_id, entity in goals.items()}
    start_ids = [entity_id for entity_id, slug in slugs.items() if slug == goal]
    if len(start_ids) != 1:
        raise CompileError([f"goal {goal!r} must name exactly one goal of {app_id!r}"])

    methods: dict[str, list[Entity]] = {}
    for entity in latest.values():
        if entity.get("kind") == "method" and entity["body"].get("executable") is True:
            methods.setdefault(str(entity["body"]["goal_entity"]), []).append(entity)

    tasks: dict[str, Any] = {}
    pending = [start_ids[0]]
    while pending:
        goal_id = pending.pop()
        name = slugs[goal_id]
        if name in tasks:
            continue
        condition = goals[goal_id]["body"].get("achieved_when")
        chosen = sorted(
            methods.get(goal_id, []), key=lambda m: (m["body"].get("rank", 100), str(m["entity_id"]))
        )
        task: dict[str, Any] = {"methods": [compiler.method(m, slugs) for m in chosen]}
        if condition:
            task["done"] = compiler.expand(condition, goal_id)
        tasks[name] = task
        pending.extend(
            str(step["goal_entity"])
            for method in chosen
            for step in method["body"]["steps"]
            if step.get("step_kind") == "sub_method" and str(step.get("goal_entity")) in goals
        )

    observers = {
        str(item["var_name"]): str(entity["body"]["tool_name"])
        for _, entity in sorted(latest.items())
        if entity.get("kind") == "capability"
        and app_id in entity.get("app_ids", [])
        and entity["body"].get("autonomy") == "read_only"
        for item in entity["body"].get("reads_writes") or []
        if item["mode"] == "writes"
    }
    domain: dict[str, Any] = {"app_id": app_id, "goal": goal, "tasks": tasks}
    if compiler.commands:
        domain["commands"] = compiler.commands
    if observers:
        domain["observers"] = observers
    issues = compiler.issues or validate_domain(domain, vocab)
    if issues:
        raise CompileError(issues)
    return domain
