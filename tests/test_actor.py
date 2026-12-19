"""Acting loop (ADR 0018). The domain is invented on purpose: the code must know no phenomenon."""

from __future__ import annotations

import json
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from metron_actor import Conductor

from metron_csk.logic.actor import advance, start, validate_domain
from metron_csk.logic.types import ValueType
from metron_csk.logic.vocabulary import StateVar, StateVocabulary

VOCAB = StateVocabulary(
    [
        StateVar("oven_hot", ValueType.BOOL),
        StateVar("crust", ValueType.ENUM, enum_values=("PALE", "GOLDEN", "BURNT")),
        StateVar("flour", ValueType.ENUM, enum_values=("WHEAT", "RYE")),
    ]
)


def eq(var: str, value: Any) -> dict[str, Any]:
    return {"op": "eq", "var": var, "value": value}


DOMAIN: dict[str, Any] = {
    "observers": {"crust": "look"},
    "commands": {"knead": {"invalidates": ["crust"]}},
    "tasks": {
        "bread": {
            "done": eq("crust", "GOLDEN"),
            "methods": [
                {"id": "plain", "steps": [{"task": "heat"}, {"do": "bake"}]},
                {"id": "again", "steps": [{"do": "knead"}, {"task": "heat"}, {"do": "bake"}]},
            ],
        },
        "heat": {
            "done": eq("oven_hot", True),
            "methods": [{"id": "switch_on", "steps": [{"do": "preheat"}]}],
        },
    },
}


class Kitchen:
    """Fake application: each bake yields the next crust."""

    def __init__(self, *crusts: str, broken: tuple[str, ...] = ()) -> None:
        self.crusts = list(crusts)
        self.broken = broken
        self.log: list[str] = []

    def execute(self, command: str, args: Any) -> dict[str, Any]:
        self.log.append(command)
        if command in self.broken:
            return {"ok": False}
        facts: dict[str, Any] = {}
        if command == "preheat":
            facts["oven_hot"] = True
        if command == "bake" and self.crusts:
            facts["crust"] = self.crusts.pop(0)
        return {"ok": True, "facts": facts}


def local_decide(domain: dict[str, Any]) -> Any:
    def decide(state: Any, event: Any) -> Any:
        if state is None:
            return start(domain, VOCAB, event["goal"], event["facts"])
        return advance(domain, VOCAB, json.loads(json.dumps(state)), event)

    return decide


def run(kitchen: Kitchen, domain: dict[str, Any] = DOMAIN, **facts: Any) -> tuple[Any, Conductor]:
    conductor = Conductor(local_decide(domain), kitchen.execute)
    return conductor.start("bread", facts), conductor


def test_domain_is_valid_and_problems_are_reported() -> None:
    assert validate_domain(DOMAIN, VOCAB) == []
    bad = {"tasks": {"x": {"methods": [{"id": "a", "max_attempts": 0, "steps": [{"task": "nope"}]}]}}}
    text = " | ".join(validate_domain(bad, VOCAB))
    assert "missing 'done'" in text and "unknown task" in text and "max_attempts" in text


def test_a_satisfied_goal_runs_nothing() -> None:
    kitchen = Kitchen()
    order, _ = run(kitchen, crust="GOLDEN")
    assert order["kind"] == "done" and kitchen.log == []


def test_missing_fact_is_observed_before_deciding() -> None:
    kitchen = Kitchen("GOLDEN")
    order, _ = run(kitchen)
    assert order["kind"] == "done"
    assert kitchen.log == ["look", "preheat", "bake"]


def test_another_method_is_tried_and_derived_facts_are_invalidated() -> None:
    kitchen = Kitchen("PALE", "GOLDEN")
    order, conductor = run(kitchen)
    assert order["kind"] == "done"
    assert kitchen.log == ["look", "preheat", "bake", "knead", "bake"]
    assert conductor.state is not None
    assert "bread/again selected" in conductor.state["trail"]


def test_fails_when_every_method_is_spent() -> None:
    order, _ = run(Kitchen("PALE", "BURNT"))
    assert order == {"kind": "failed", "reason": "task bread has no applicable method left"}


def test_a_failed_command_abandons_the_method() -> None:
    kitchen = Kitchen("GOLDEN", broken=("preheat",))
    order, _ = run(kitchen)
    assert order["kind"] == "failed" and "bake" not in kitchen.log


def test_unknown_applicability_never_selects_a_method() -> None:
    domain = {"tasks": {"bread": {"done": eq("crust", "GOLDEN"), "methods": [
        {"id": "rye", "when": eq("flour", "RYE"), "steps": [{"do": "bake"}]}]}}}
    kitchen = Kitchen("GOLDEN")
    order, _ = run(kitchen, domain)
    assert order["kind"] == "failed" and kitchen.log == []


def test_question_stops_the_loop_until_a_valid_answer() -> None:
    domain = {"tasks": {"bread": {"done": eq("crust", "GOLDEN"), "methods": [
        {"id": "ask", "steps": [{"ask": "flour", "question": "Which flour?"}, {"do": "bake"}]}]}}}
    kitchen = Kitchen("GOLDEN")
    order, conductor = run(kitchen, domain)
    assert order["kind"] == "ask" and kitchen.log == []
    assert "problem" in conductor.answer("CORN")
    assert conductor.answer("RYE")["kind"] == "done"


def test_external_change_reevaluates_from_the_goal() -> None:
    kitchen = Kitchen("GOLDEN", "GOLDEN")
    _, conductor = run(kitchen)
    kitchen.log.clear()
    assert conductor.external_change(invalidates=("crust",))["kind"] == "done"
    assert kitchen.log == ["look", "bake"]  # the oven is still hot: not heated again


def test_resume_after_the_service_or_a_command_raises() -> None:
    kitchen = Kitchen("GOLDEN")
    decide = local_decide(DOMAIN)
    failures = {"decide": 1, "execute": 1}

    def flaky_decide(state: Any, event: Any) -> Any:
        if event["type"] == "result" and failures["decide"]:
            failures["decide"] -= 1
            raise ConnectionError
        return decide(state, event)

    def flaky_execute(command: str, args: Any) -> Any:
        if command == "bake" and failures["execute"]:
            failures["execute"] -= 1
            raise TimeoutError
        return kitchen.execute(command, args)

    conductor = Conductor(flaky_decide, flaky_execute)
    with pytest.raises(ConnectionError):
        conductor.start("bread")
    with pytest.raises(TimeoutError):
        conductor.resume()
    assert conductor.resume()["kind"] == "done"
    assert kitchen.log == ["look", "preheat", "bake"]


def test_event_that_does_not_match_the_order_is_rejected() -> None:
    reply = start(DOMAIN, VOCAB, "bread")
    with pytest.raises(ValueError):
        advance(DOMAIN, VOCAB, reply["state"], {"type": "answer", "value": "RYE"})


crusts = st.lists(st.sampled_from(["PALE", "GOLDEN", "BURNT", "NOT_A_CRUST"]), max_size=6)
broken = st.sets(st.sampled_from(["look", "preheat", "bake", "knead"]))


@given(crusts, broken)
def test_always_terminates_deterministically_and_done_means_observed(
    outcomes: list[str], failing: set[str]
) -> None:
    first, second = Kitchen(*outcomes, broken=tuple(failing)), Kitchen(*outcomes, broken=tuple(failing))
    order, conductor = run(first)
    assert order["kind"] in ("done", "failed")
    assert len(first.log) <= 10
    assert conductor.state is not None
    if order["kind"] == "done":
        assert conductor.state["facts"]["crust"] == "GOLDEN"
    assert run(second)[0] == order and second.log == first.log
