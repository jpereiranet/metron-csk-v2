"""M0-M10 trace mining pipeline: trace events -> executable MTH-* candidates (M7)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from metron_csk.logic import (
    SimulationResult,
    StateVocabulary,
    validate_effect_against_vocabulary,
    validate_predicate_against_vocabulary,
)
from metron_csk.logic.method_simulation import simulate_method_entity
from metron_csk.mining.deliberation_trace import (
    AppDecisionRecord,
    DeliberationRecord,
    parse_app_decisions,
    parse_deliberations,
)
from metron_csk.mining.evidence import is_evidence_directory, read_evidence_package
from metron_csk.mining.gui_trace import load_session_directory

# Canonical mapping from v1/v2 module_id or operation_id to camera_calibration tool names
_OP_TO_TOOL: dict[str, str] = {
    "raw_target": "load_stage_01_image",
    "target_geometry": "detect_stage_02_target",
    "target_confirm": "confirm_stage_02_target",
    "cgats_reference": "load_stage_03_cgats",
    "cgats_sample": "run_stage_04_sampling",
    "sampling": "run_stage_04_sampling",
    "uniformity": "run_stage_05_uniformity",
    "dataset_prep": "prepare_stage_05_06_dataset",
    "model_fit": "fit_and_compare_stage_07_models",
    "models": "fit_and_compare_stage_07_models",
    "validation": "run_stage_08_validation",
    "analysis": "run_stage_08_validation",
    "tone_curve": "configure_stage_08b_tone_curve",
    "profile_export": "export_stage_09_profile",
    "profiles": "export_stage_09_profile",
    "load_stage_01_image": "load_stage_01_image",
    "detect_stage_02_target": "detect_stage_02_target",
    "confirm_stage_02_target": "confirm_stage_02_target",
    "load_stage_03_cgats": "load_stage_03_cgats",
    "run_stage_04_sampling": "run_stage_04_sampling",
    "run_stage_05_uniformity": "run_stage_05_uniformity",
    "prepare_stage_05_06_dataset": "prepare_stage_05_06_dataset",
    "fit_and_compare_stage_07_models": "fit_and_compare_stage_07_models",
    "run_stage_08_validation": "run_stage_08_validation",
    "configure_stage_08b_tone_curve": "configure_stage_08b_tone_curve",
    "export_stage_09_profile": "export_stage_09_profile",
    "generate_calibration_manifest": "generate_calibration_manifest",
}

# Operation ids emitted by the camera-calibrations trace recorder. ``None`` marks operations that are
# traced but are not a workflow step; they must not fall back to the module-level mapping.
_APP_OPERATION_TO_TOOL: dict[str, str | None] = {
    "camera_calibration.raw.load": "load_stage_01_image",
    "camera_calibration.target.detect": "detect_stage_02_target",
    "camera_calibration.target.confirm": "confirm_stage_02_target",
    "camera_calibration.cgats.load": "load_stage_03_cgats",
    "camera_calibration.cfa.sample": "run_stage_04_sampling",
    "camera_calibration.uniformity.diagnose": "run_stage_05_uniformity",
    "camera_calibration.dataset.prepare": "prepare_stage_05_06_dataset",
    "camera_calibration.models.evaluate": "fit_and_compare_stage_07_models",
    "camera_calibration.model.fit": "fit_and_compare_stage_07_models",
    "camera_calibration.validation.compare": "run_stage_08_validation",
    "camera_calibration.tone_curve.configure": "configure_stage_08b_tone_curve",
    "camera_calibration.profile.export": "export_stage_09_profile",
    "camera_calibration.cal_manifest.export": "export_stage_09_profile",
    "camera_calibration.validation.model": "run_stage_08_validation",
    "camera_calibration.metadata.override": None,
    "camera_calibration.advisor.plan": None,
    "camera_calibration.decision.select_model": None,
    "camera_calibration.profile.audit": None,
}

_DEFAULT_TOOL_EFFECTS: dict[str, list[dict[str, Any]]] = {
    "load_stage_01_image": [
        {"var": "raw_loaded", "set": True},
        {"var": "workflow_mode", "set": "RAW_TO_DCP"},
    ],
    "detect_stage_02_target": [{"var": "target_detected", "set": True}],
    "confirm_stage_02_target": [{"var": "target_geometry_confirmed", "set": True}],
    "load_stage_03_cgats": [{"var": "reference_loaded", "set": True}],
    "run_stage_04_sampling": [{"var": "measurements_sampled", "set": True}],
    "run_stage_05_uniformity": [{"var": "uniformity_checked", "set": True}],
    "prepare_stage_05_06_dataset": [{"var": "prepared_dataset_available", "set": True}],
    "fit_and_compare_stage_07_models": [{"var": "fitted_model_count", "set": 1}],
    "run_stage_08_validation": [],
    "configure_stage_08b_tone_curve": [{"var": "tone_curve_preset", "set": "LINEAR_IDENTITY"}],
    "export_stage_09_profile": [{"var": "profile_exported", "set": True}],
}

_DEFAULT_TOOL_GUARDS: dict[str, dict[str, Any]] = {
    "detect_stage_02_target": {"op": "eq", "var": "raw_loaded", "value": True},
    "confirm_stage_02_target": {"op": "eq", "var": "target_detected", "value": True},
    "run_stage_04_sampling": {
        "op": "and",
        "args": [
            {"op": "eq", "var": "target_geometry_confirmed", "value": True},
            {"op": "eq", "var": "reference_loaded", "value": True},
        ],
    },
    "run_stage_05_uniformity": {"op": "eq", "var": "measurements_sampled", "value": True},
    "prepare_stage_05_06_dataset": {"op": "eq", "var": "measurements_sampled", "value": True},
    "fit_and_compare_stage_07_models": {
        "op": "eq",
        "var": "prepared_dataset_available",
        "value": True,
    },
    "run_stage_08_validation": {"op": "ge", "var": "fitted_model_count", "value": 1},
    "export_stage_09_profile": {"op": "ge", "var": "fitted_model_count", "value": 1},
    "generate_calibration_manifest": {"op": "ge", "var": "fitted_model_count", "value": 1},
}


@dataclass(frozen=True, slots=True)
class TraceStepEvent:
    sequence: int
    session_id: str
    event_type: str
    module_id: str | None
    operation_id: str | None
    tool_name: str | None
    goal_id: str | None
    plan_id: str | None
    outcome: Any
    state_before: dict[str, Any]
    state_after: dict[str, Any]
    # Decision points that gated this step, with the options offered (ADR 0012). Malformed records are
    # reported in ``deliberation_issues``; they are never dropped silently nor repaired by guessing.
    deliberations: tuple[DeliberationRecord, ...] = ()
    deliberation_issues: tuple[str, ...] = ()
    # ``arguments`` are what the caller requested; ``effective_arguments`` include resolved defaults. A
    # parameter in the second and not in the first was defaulted, not chosen (design 10.2).
    arguments: Mapping[str, Any] = field(default_factory=dict)
    effective_arguments: Mapping[str, Any] = field(default_factory=dict)
    # Declared by the capture on the event that ends a goal: success | failure | abandoned.
    goal_outcome: str | None = None
    metrics: Mapping[str, float] = field(default_factory=dict)
    origin: str | None = None
    # ISO-8601 time the step started and the acceptance verdict of its rules, when the capture records them.
    timestamp: str | None = None
    acceptance_result: str | None = None
    # Who ran the step (human, agent, deterministic_advisor...) and the decisions the application logged
    # around it. Applied defaults are in ``resolved_defaults``.
    actor_type: str | None = None
    app_decisions: tuple[AppDecisionRecord, ...] = ()
    resolved_defaults: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class GateVerdict:
    passed: bool
    reasons: tuple[str, ...]
    simulation: SimulationResult | None


def ingest_trace_events(events_source: Path | Sequence[Mapping[str, Any]]) -> list[TraceStepEvent]:
    """M0-M1: Ingest raw JSONL or event dicts into normalized ``TraceStepEvent`` objects."""
    if isinstance(events_source, Path) and events_source.is_dir():
        if is_evidence_directory(events_source):
            raw_events = read_evidence_package(events_source).events
        else:
            raw_events = load_session_directory(events_source)
    elif isinstance(events_source, Path):
        raw_events = [
            json.loads(line)
            for line in events_source.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    else:
        raw_events = [dict(e) for e in events_source]

    out: list[TraceStepEvent] = []
    for ev in raw_events:
        ext_m7 = (ev.get("extensions") or {}).get("csk_m7") or {}
        op_id = ev.get("operation") or ev.get("operation_id")
        if isinstance(op_id, Mapping):
            op_id = op_id.get("operation_id") or op_id.get("id")
        tool_name = ext_m7.get("tool_name")
        if not tool_name and isinstance(op_id, str) and op_id.startswith("camera_calibration.mcp."):
            tool_name = op_id.split(".")[-1]
        deliberations, delib_issues = parse_deliberations(ext_m7.get("deliberations"))
        app_decisions, app_issues = parse_app_decisions(ext_m7.get("app_decisions"))
        out.append(
            TraceStepEvent(
                sequence=int(ev.get("sequence", len(out) + 1)),
                session_id=str(ev.get("session_id", "unknown")),
                event_type=str(ev.get("event_type", "")),
                module_id=ev.get("module_id"),
                operation_id=str(op_id) if op_id else None,
                tool_name=str(tool_name) if tool_name else None,
                goal_id=ext_m7.get("goal_id"),
                plan_id=ext_m7.get("plan_id"),
                outcome=ev.get("outcome"),
                state_before=dict(ev.get("state_before") or {}),
                state_after=dict(ev.get("state_after") or {}),
                deliberations=tuple(deliberations),
                deliberation_issues=tuple([*delib_issues, *app_issues]),
                arguments=dict(ext_m7.get("arguments") or ev.get("arguments") or {}),
                effective_arguments=dict(
                    ext_m7.get("effective_arguments") or ev.get("effective_arguments") or {}
                ),
                goal_outcome=ext_m7.get("goal_outcome"),
                metrics={
                    str(k): float(v)
                    for k, v in (ext_m7.get("metrics") or {}).items()
                    if isinstance(v, (int, float)) and not isinstance(v, bool)
                },
                origin=ext_m7.get("origin"),
                timestamp=ext_m7.get("timestamp") or ev.get("timestamp"),
                acceptance_result=ext_m7.get("acceptance_result"),
                actor_type=ext_m7.get("actor_type"),
                app_decisions=tuple(app_decisions),
                resolved_defaults=dict(ev.get("resolved_defaults") or {}),
            )
        )
    return out


def _resolve_tool(ev: TraceStepEvent) -> str | None:
    if ev.operation_id in _APP_OPERATION_TO_TOOL:
        return _APP_OPERATION_TO_TOOL[ev.operation_id]
    if ev.tool_name and ev.tool_name in _OP_TO_TOOL:
        return _OP_TO_TOOL[ev.tool_name]
    if ev.operation_id:
        tail = ev.operation_id.split(".")[-1]
        if tail in _OP_TO_TOOL:
            return _OP_TO_TOOL[tail]
    # An operation the application names but this mapping does not know is not guessed from its module:
    # that is how a manifest export used to be mined as a DCP profile export.
    if ev.operation_id and ev.operation_id.startswith("camera_calibration."):
        return None
    if ev.module_id and ev.module_id in _OP_TO_TOOL:
        return _OP_TO_TOOL[ev.module_id]
    return None


def _is_completed_step(ev: TraceStepEvent) -> bool:
    """Only finished operations are steps; settings changes, artifacts and failures are not."""
    if ev.event_type not in {"", "operation.completed"}:
        return False
    if isinstance(ev.outcome, Mapping):
        return ev.outcome.get("execution_status") in {None, "completed"}
    return True


def infer_effects_from_state_diff(
    state_before: Mapping[str, Any],
    state_after: Mapping[str, Any],
    vocab: StateVocabulary,
) -> list[dict[str, Any]]:
    """M5: Infer typed effects by diffing state_before vs state_after within vocabulary."""
    effects: list[dict[str, Any]] = []
    for k, after_val in sorted(state_after.items()):
        if k not in vocab:
            continue
        if k not in state_before or state_before[k] != after_val:
            effects.append({"var": k, "set": after_val})
    return effects


def mine_candidate_method(
    events_source: Path | Sequence[Mapping[str, Any]],
    *,
    cap_by_tool: Mapping[str, str],
    vocab: StateVocabulary,
    method_id: str = "MTH-900001",
    goal_id: str = "GOL-000001",
    slug: str = "mined_calibration_candidate",
    label_en: str = "Mined Calibration Candidate Method",
) -> tuple[dict[str, Any], GateVerdict]:
    """Run M0-M10 mining pipeline on trace events and return ``(method_entity, gate_verdict)``."""
    events = ingest_trace_events(events_source)

    # M2-M7: Normalize to tool sequence, deduplicate consecutive identical tools, infer guards/effects
    steps: list[dict[str, Any]] = []
    seen_tools: list[str] = []
    produced_vars: set[str] = set()
    for ev in events:
        if not _is_completed_step(ev):
            continue
        tool = _resolve_tool(ev)
        if tool is None or tool not in cap_by_tool:
            continue
        if seen_tools and seen_tools[-1] == tool:
            continue
        seen_tools.append(tool)

        diff_effects = infer_effects_from_state_diff(ev.state_before, ev.state_after, vocab)
        effects = diff_effects if diff_effects else list(_DEFAULT_TOOL_EFFECTS.get(tool, []))
        guard = _DEFAULT_TOOL_GUARDS.get(tool)
        if guard is not None:
            needed = {
                issue_var
                for issue_var in (
                    [guard["var"]] if "var" in guard else [a["var"] for a in guard.get("args", [])]
                )
            }
            if not needed <= produced_vars:
                guard = None
        for eff in effects:
            if "var" in eff:
                produced_vars.add(str(eff["var"]))

        step_obj: dict[str, Any] = {
            "step_id": f"m_{len(steps) + 1:02d}_{tool}",
            "step_kind": "capability",
            "intent": f"Execute {tool}",
            "capability_any_of": [cap_by_tool[tool]],
            "effects": effects,
        }
        if guard is not None:
            step_obj["guard"] = guard
        steps.append(step_obj)

    edges = [
        {
            "src_step": steps[i]["step_id"],
            "dst_step": steps[i + 1]["step_id"],
            "condition": None,
            "edge_kind": "seq",
        }
        for i in range(len(steps) - 1)
    ]

    method_entity: dict[str, Any] = {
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
        "summary": f"Candidate method mined from {len(events)} trace events ({len(steps)} steps).",
        "body": {
            "goal_entity": goal_id,
            "applicability": {"op": "eq", "var": "workflow_mode", "value": "RAW_TO_DCP"},
            "exclusions": [],
            "origin": "mined",
            "min_autonomy": "reversible",
            "steps": steps,
            "edges": edges,
        },
        "review": {"verification_level": "pending_visual_check"},
        "ip_clearance": "proprietary_formalization",
    }

    verdict = check_agent_executable_gate(
        method_entity, known_cap_ids=set(cap_by_tool.values()), vocab=vocab
    )
    return method_entity, verdict


def check_agent_executable_gate(
    method_entity: Mapping[str, Any],
    *,
    known_cap_ids: set[str],
    vocab: StateVocabulary,
    initial_facts: Mapping[str, Any] | None = None,
) -> GateVerdict:
    """M10: Verify capability references, vocabulary guards/effects, and full simulation."""
    reasons: list[str] = []
    steps = method_entity.get("body", {}).get("steps", [])
    if not steps:
        return GateVerdict(passed=False, reasons=("Method has zero steps",), simulation=None)

    for st in steps:
        sid = str(st.get("step_id", "?"))
        for cid in st.get("capability_any_of", []):
            if cid not in known_cap_ids:
                reasons.append(f"Step {sid} references unknown capability {cid!r}")
        if st.get("guard") is not None:
            for issue in validate_predicate_against_vocabulary(st["guard"], vocab):
                reasons.append(f"Step {sid} guard issue: {issue.message}")
        for eff in st.get("effects", []):
            for issue in validate_effect_against_vocabulary(eff, vocab):
                reasons.append(f"Step {sid} effect issue: {issue.message}")

    sim = simulate_method_entity(dict(method_entity), dict(initial_facts or {}), vocab)
    if not sim.completed:
        reasons.append(f"Simulation blocked at {sim.blocked_at!r} (missing={sim.missing_vars})")

    return GateVerdict(passed=not reasons, reasons=tuple(reasons), simulation=sim)
