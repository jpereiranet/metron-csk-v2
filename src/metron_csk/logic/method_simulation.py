"""Simulating the steps of a method entity against a state."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from metron_csk.logic.effects import SimulatedStep, SimulationResult, parse_effect, simulate_steps
from metron_csk.logic.vocabulary import StateVocabulary


def simulate_method_entity(
    method_entity: Mapping[str, Any],
    initial_state: dict[str, Any],
    vocab: StateVocabulary,
) -> SimulationResult:
    """Run ``metron_csk.logic.simulate_steps`` across a curated method entity."""
    sim_steps = [
        SimulatedStep(
            step_id=str(raw_step["step_id"]),
            guard=raw_step.get("guard"),
            effects=tuple(parse_effect(e) for e in raw_step.get("effects", [])),
        )
        for raw_step in method_entity["body"]["steps"]
    ]
    return simulate_steps(initial_state, sim_steps, vocab)
