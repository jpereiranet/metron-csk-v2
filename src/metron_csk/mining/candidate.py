"""M7/M9/M10: synthesis of a ``MethodCandidate`` from episodes, and its verification (roadmap MP8).

Everything here is deterministic. No language model writes any field: labels and intents are templates in
canonical English. A candidate is always ``draft`` with ``pending_visual_check``; promotion is a human
decision.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Any

from metron_csk.logic import StateVocabulary, validate_predicate_against_vocabulary
from metron_csk.mining.decisions import (
    BranchRule,
    DecisionContrast,
    DecisionPointSpec,
    contrast_with_decision_points,
    learn_branch_rules,
    parameter_profile,
)
from metron_csk.mining.episodes import Episode, ToolContract, infer_tool_contracts
from metron_csk.mining.pipeline import GateVerdict, check_agent_executable_gate
from metron_csk.mining.process import END, ProcessModel, discover_process
from metron_csk.mining.quality import EvidenceReport, assess_evidence, split_sessions


@dataclass(frozen=True, slots=True)
class Candidate:
    entity: dict[str, Any]
    verdict: GateVerdict
    evidence: EvidenceReport
    model: ProcessModel
    contracts: Mapping[str, ToolContract]
    rules: tuple[BranchRule, ...]
    contrasts: tuple[DecisionContrast, ...]

    @property
    def promotable(self) -> bool:
        """Executable *and* backed by enough evidence. Still needs human review to leave ``draft``."""
        return self.verdict.passed and self.evidence.promotable


GOAL_STEP = "reach_goal"


def _unify_goal_step(successful: Sequence[Episode]) -> tuple[list[Episode], tuple[str, ...]]:
    """Give the step that reaches the goal one name when different tools reach it.

    A successful episode ends with that step. Left apart, alternative ways of finishing look like two
    optional steps, and a method could end without ever reaching its goal. Returns the episodes and the
    alternative tools (empty when a single tool finishes every episode, and nothing is renamed).
    """
    alternatives = tuple(sorted({e.steps[-1].tool for e in successful}))
    if len(alternatives) < 2:
        return list(successful), ()
    renamed = [
        replace(e, steps=(*e.steps[:-1], replace(e.steps[-1], tool=GOAL_STEP))) for e in successful
    ]
    return renamed, alternatives


def _can_be_default(value: Any) -> bool:
    """Not an absent value, and not a path the recorder redacted."""
    return value not in (None, "null") and not str(value).startswith("redacted://")


def _negate(pred: dict[str, Any]) -> dict[str, Any]:
    return {"op": "not", "arg": pred}


def build_candidate(
    episodes: Sequence[Episode],
    *,
    cap_by_tool: Mapping[str, str],
    vocab: StateVocabulary,
    goal_id: str,
    method_id: str,
    slug: str,
    label_en: str,
    applicability: Mapping[str, Any],
    decision_specs: Sequence[DecisionPointSpec] = (),
    accepted_args: Mapping[str, frozenset[str]] | None = None,
    min_sessions: int = 5,
    min_contract_sessions: int = 3,
    validation_fraction: float = 0.3,
) -> Candidate:
    own = [e for e in episodes if e.goal_id in (None, goal_id) and e.steps]
    train, held_out = split_sessions(own, validation_fraction=validation_fraction)
    successful, goal_tools = _unify_goal_step([e for e in train if e.outcome == "success"])
    caps_of: dict[str, list[str]] = {tool: [cap] for tool, cap in cap_by_tool.items()}
    if goal_tools:
        caps_of[GOAL_STEP] = sorted({cap_by_tool[t] for t in goal_tools if t in cap_by_tool})

    model = discover_process(successful)
    assumed = {
        a["var"]: a["value"]
        for a in ([applicability] if applicability.get("op") == "eq" else applicability.get("args", []))
        if isinstance(a, Mapping) and a.get("op") == "eq" and "var" in a
    }
    contracts = infer_tool_contracts(successful, vocab, min_sessions=min_contract_sessions, assumed=assumed)
    rules = tuple(learn_branch_rules(successful, model.choice_points))
    contrasts = tuple(contrast_with_decision_points(rules, decision_specs))
    evidence = assess_evidence(train, held_out, min_sessions=min_sessions)

    tools = [t for t in model.backbone if caps_of.get(t)]
    step_id = {t: f"m_{i + 1:02d}_{t}" for i, t in enumerate(tools)}
    steps: list[dict[str, Any]] = []
    unverified: list[str] = []
    param_ranges: dict[str, dict[str, Any]] = {}
    for tool in tools:
        contract = contracts.get(tool)
        step: dict[str, Any] = {
            "step_id": step_id[tool],
            "step_kind": "capability",
            "intent": f"Reach the goal with one of: {', '.join(goal_tools)}"
            if tool == GOAL_STEP
            else f"Execute {tool}",
            "capability_any_of": caps_of[tool],
            "effects": [{"var": k, "set": v} for k, v in sorted(contract.effects.items())]
            if contract
            else [],
        }
        if contract is None:
            unverified.append(tool)
        elif contract.guard is not None:
            step["guard"] = contract.guard
        if tool in model.optional:
            step["optional"] = True
        defaults: dict[str, Any] = {}
        for name, ps in parameter_profile(successful, tool).items():
            # Arguments of alternative tools are not interchangeable, so the merged step gets no defaults.
            # A default is only what never varied: a frequent value of an argument that depends on the
            # input, or on an open decision, would be wrong for the other cases.
            # A trace can record the parameters of the application's screen, which the tool may not take.
            taken = accepted_args is None or name in accepted_args.get(tool, frozenset())
            if tool != GOAL_STEP and taken and len(ps.choices) == 1 and _can_be_default(ps.most_chosen):
                defaults[name] = ps.most_chosen
            param_ranges.setdefault(tool, {})[name] = {
                "chosen": ps.chosen,
                "defaulted": ps.defaulted,
                "low": ps.low,
                "high": ps.high,
            }
        if defaults:
            step["default_args"] = defaults
        steps.append(step)

    edges: list[dict[str, Any]] = [
        {"src_step": step_id[a], "dst_step": step_id[b], "condition": None, "edge_kind": "seq"}
        for a, b in pairwise(tools)
    ]
    extra_reasons: list[str] = []
    unexplained = [cp.after for cp in model.choice_points if cp.after not in {r.after for r in rules}]
    for rule in rules:
        for target, cond in (
            (rule.when_true, rule.predicate()),
            (rule.when_false, _negate(rule.predicate())),
        ):
            if target == END or rule.after not in step_id or target not in step_id:
                continue
            issues = validate_predicate_against_vocabulary(cond, vocab)
            if issues:
                extra_reasons.append(
                    f"branch {rule.after}->{target}: " + "; ".join(i.message for i in issues)
                )
                continue
            edges.append(
                {
                    "src_step": step_id[rule.after],
                    "dst_step": step_id[target],
                    "condition": cond,
                    "edge_kind": "branch",
                }
            )

    entity: dict[str, Any] = {
        "entity_id": method_id,
        "kind": "method",
        "slug": slug,
        "version": "1.0.0",
        "canonical_lang": "en",
        "status": "draft",
        "visibility": "licensed",
        "exposure": "full",
        "app_ids": ["camera_calibration"],
        "product_modules": ["core_science", "pro_calibration"],
        "domains": ["colorimetry", "device_characterization"],
        "label": label_en,
        "summary": (
            f"Candidate method mined from {model.episodes} successful episode(s) "
            f"({len(steps)} steps); evidence: {evidence.status}."
        ),
        "body": {
            "goal_entity": goal_id,
            "applicability": dict(applicability),
            "exclusions": [],
            "origin": "mined",
            "min_autonomy": "reversible",
            "steps": steps,
            "edges": edges,
            "confidence": {
                "evidence_status": evidence.status,
                "evidence_reasons": list(evidence.reasons),
                "discovery": {"episodes": evidence.discovery.n, "successes": evidence.discovery.successes},
                "validation": {"episodes": evidence.validation.n, "successes": evidence.validation.successes},
                "step_support": {t: round(model.support_ratio(t), 4) for t in tools},
                "variants": len(model.variants),
                "steps_without_contract": sorted(unverified),
                "unexplained_choice_points": sorted(unexplained),
                "parameters": param_ranges,
                "source_episodes": sorted(e.key for e in successful),
            },
        },
        "review": {"verification_level": "pending_visual_check"},
        "ip_clearance": "proprietary_formalization",
    }
    verdict = check_agent_executable_gate(entity, known_cap_ids=set(cap_by_tool.values()), vocab=vocab)
    if extra_reasons:
        verdict = GateVerdict(False, (*verdict.reasons, *extra_reasons), verdict.simulation)
    return Candidate(entity, verdict, evidence, model, contracts, rules, contrasts)
