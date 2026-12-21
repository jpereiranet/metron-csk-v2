"""The refinement goal (E1) compiles and is walked: simulate, judge with the rules, apply."""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any

import pytest
from metron_actor import Conductor

from metron_csk.logic.actor import advance, start, validate_domain
from metron_csk.logic.method_compiler import compile_domain
from tests.test_domain_g0 import BUNDLE, VOCAB

F = "finding.refine_calibration_model."
GOAL = "refine_for_purpose"
DOMAIN = compile_domain(deepcopy(BUNDLE["entities"]), VOCAB, app_id="camera_calibration", goal=GOAL)


class App:
    """Fake application: the simulated and the applied refinement report the same figures."""

    def __init__(
        self,
        mean: tuple[float, float] = (2.2, 1.8),
        peak: tuple[float, float] = (3.4, 2.9),
        measured_on: str | None = "test_dataset",
    ) -> None:
        self.mean, self.peak, self.measured_on = mean, peak, measured_on
        self.calls: list[dict[str, Any]] = []

    def execute(self, command: str, args: Any) -> dict[str, Any]:
        self.calls.append({"command": command, **args})
        applied = bool(args.get("apply"))
        facts: dict[str, Any] = {
            F + "registered": applied,
            F + "delta_e00.mean.before": self.mean[0],
            F + "delta_e00.mean.after": self.mean[1],
            F + "delta_e00.mean.gain": self.mean[0] - self.mean[1],
            F + "delta_e00.max.before": self.peak[0],
            F + "delta_e00.max.after": self.peak[1],
            F + "delta_e00.max.gain": self.peak[0] - self.peak[1],
        }
        if self.measured_on is not None:
            facts[F + "measured_on"] = self.measured_on
        return {"ok": True, "facts": facts}


def _decide(state: Any, event: Any) -> Any:
    if state is None:
        return start(DOMAIN, VOCAB, event["goal"], event["facts"])
    return advance(DOMAIN, VOCAB, json.loads(json.dumps(state)), event)


def _run(app: App, weighting: str = "none") -> tuple[Any, Conductor]:
    conductor = Conductor(_decide, app.execute)
    return conductor.start(DOMAIN["goal"], {"refine.weighting": weighting}), conductor


def test_domain_is_valid() -> None:
    assert validate_domain(DOMAIN, VOCAB) == []


def test_a_refinement_within_the_reference_is_simulated_then_applied() -> None:
    app = App(mean=(2.2, 1.8))
    order, _ = _run(app)
    assert order["kind"] == "done"
    assert [(c["apply"], c["priority"]) for c in app.calls] == [(False, "worst"), (True, "worst")]


def test_a_mean_up_to_2_5_is_the_price_of_lowering_a_peak_above_3() -> None:
    app = App(mean=(2.6, 2.4), peak=(3.6, 2.9))
    assert _run(app)[0]["kind"] == "done"


@pytest.mark.parametrize(
    "app",
    [
        App(mean=(2.6, 2.4), peak=(2.9, 2.5)),  # no peak above 3 to justify a mean above 2
        App(mean=(1.9, 1.85), peak=(2.5, 2.46)),  # gain under 0.1 in both the mean and the maximum
    ],
)
def test_a_refinement_outside_the_reference_asks_before_applying(app: App) -> None:
    order, conductor = _run(app)
    assert order["kind"] == "ask" and [c["apply"] for c in app.calls] == [False]
    assert conductor.answer(True)["kind"] == "done"
    assert [c["apply"] for c in app.calls] == [False, True]


def test_refusing_applies_nothing() -> None:
    app = App(mean=(1.9, 1.85), peak=(2.5, 2.46))
    _, conductor = _run(app)
    assert conductor.answer(False)["kind"] == "failed"
    assert [c["apply"] for c in app.calls] == [False]


def test_where_it_was_measured_is_left_to_the_decision_point_when_applying() -> None:
    # DIA-900036 asks it at apply time; the goal must not ask the same thing a second time.
    for measured in ("fit_dataset", None):
        app = App(measured_on=measured)
        assert _run(app)[0]["kind"] == "done"



@pytest.mark.parametrize(
    ("weighting", "priority"), [("none", "worst"), ("palette", "mean"), ("errors", "mean")]
)
def test_the_weighting_the_application_states_picks_the_method(weighting: str, priority: str) -> None:
    app = App()
    order, _ = _run(app, weighting)
    assert order["kind"] == "done"
    assert {c["priority"] for c in app.calls} == {priority}


def test_without_a_weighting_nothing_is_run() -> None:
    app = App()
    conductor = Conductor(_decide, app.execute)
    order = conductor.start(DOMAIN["goal"], {})
    assert order["kind"] == "failed" and app.calls == []
