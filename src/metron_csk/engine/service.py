"""Core Metron CSK v2 knowledge, planning, verification, and diagnostic engine (M6)."""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from metron_csk.engine.store_backend import ATTESTED_SOURCE, KnowledgeBackend, SessionRecord
from metron_csk.knowledge_m5 import simulate_method_entity
from metron_csk.logic import (
    OnUnknownPolicy,
    RuleEvaluation,
    RuleScope,
    RuleSpec,
    Severity,
    TruthValue,
    evaluate_compliance,
    evaluate_predicate,
    evaluate_rule,
)
from metron_csk.logic.actor import advance as advance_acting
from metron_csk.logic.actor import start as start_acting
from metron_csk.logic.ast import extract_predicate_vars
from metron_csk.logic.deliberation import DecisionPoint
from metron_csk.logic.deliberation import deliberate as deliberate_over
from metron_csk.logic.method_compiler import compile_domain
from metron_csk.mining.outcomes import FINAL_STATUS, OutcomeRow, RuntimeRows, StepRunRow
from metron_csk.store.experience import ACCEPTANCE_VALUES
from metron_csk.store.exposure import ExposureContext, public_decision

_LOG = logging.getLogger(__name__)

_AUTONOMY_ORDER = {
    "read_only": 0,
    "user_gate": 1,
    "reversible": 2,
    "irreversible": 3,
}


# Truth value under which a rule's authored ``message_template`` is the right thing to say:
# safety/compliance templates describe the failure, applicability/acceptance ones the trigger.
_TEMPLATE_TRUTH = {
    "safety": TruthValue.FALSE,
    "compliance": TruthValue.FALSE,
    "applicability": TruthValue.TRUE,
    "acceptance": TruthValue.TRUE,
}
_OUTCOME_TEXTS = {
    "en": {
        "unknown": "{label}: cannot be evaluated, missing {missing}. Action: {action}.",
        "satisfied": "{label}: satisfied ({observed}). Action: {action}.",
        "violated": "{label}: not satisfied ({observed}). Action: {action}.",
        "not_triggered": "{label}: not triggered ({observed}). Action: {action}.",
        "triggered": "{label}: triggered ({observed}). Action: {action}.",
        "unattested": (
            "{label}: the condition holds for the values given, but {missing} was not recorded by the "
            "application, so it is not valid as compliance evidence."
        ),
    },
    "es": {
        "unknown": "{label}: no se puede evaluar, falta {missing}. Acción: {action}.",
        "satisfied": "{label}: se cumple ({observed}). Acción: {action}.",
        "violated": "{label}: no se cumple ({observed}). Acción: {action}.",
        "not_triggered": "{label}: no se activa ({observed}). Acción: {action}.",
        "triggered": "{label}: se activa ({observed}). Acción: {action}.",
        "unattested": (
            "{label}: la condición se cumple con los valores aportados, pero {missing} no lo ha registrado "
            "la aplicación, así que no vale como evidencia de conformidad."
        ),
    },
}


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


class _SafeFormatDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return "unknown"


def _canonical_hash(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


class MetronEngine:
    """Deterministic service layer backing both the HTTP API and MCP server (M6)."""

    def __init__(self, backend: KnowledgeBackend) -> None:
        self.backend = backend

    def _envelope(
        self,
        session: SessionRecord | None,
        payload: dict[str, Any],
        *,
        text: str,
        user_text: str | None = None,
        detail_level: str = "standard",
    ) -> dict[str, Any]:
        out: dict[str, Any] = {
            "release_id": self.backend.release_id,
            "capability_digest": (
                session.capability_digest if session else self.backend.capability_digest
            ),
            "detail_level": detail_level,
            "text": text,
            "user_text": user_text if user_text is not None else text,
        }
        if session is not None:
            out["session_id"] = session.session_id
        out.update(payload)
        return out

    def _localize_field(
        self,
        entity: Mapping[str, Any],
        field_name: str,
        lang: str,
        fallback_en: str,
    ) -> tuple[str, str]:
        if lang == "en":
            return fallback_en, fallback_en
        tr = self.backend.get_translation(
            str(entity["entity_id"]), str(entity["version"]), field_name, lang
        )
        return fallback_en, (tr if tr is not None else fallback_en)

    def _cap_tool_name(self, ctx: ExposureContext, cap_id: str) -> str:
        cap = self.backend.get_entity(ctx, cap_id, include_unredacted_internal=True)
        if cap is not None and isinstance(cap.get("body"), Mapping):
            return str(cap["body"].get("tool_name", cap_id))
        return cap_id

    # 1. csk_open_session
    def open_session(
        self,
        *,
        user_subject: str,
        user_id: str,
        client_id: str,
        role: str,
        app_id: str,
        app_version: str,
        capability_digest: str,
        exposure_ctx: ExposureContext,
        agent_id: str | None = None,
        autonomy_level: int = 2,
        lang: str = "en",
    ) -> dict[str, Any]:
        digest_match = (
            not self.backend.capability_digest
            or capability_digest == self.backend.capability_digest
        )
        rec = self.backend.create_session(
            user_subject=user_subject,
            user_id=user_id,
            client_id=client_id,
            role=role,
            app_id=app_id,
            app_version=app_version,
            capability_digest=capability_digest,
            autonomy_level=autonomy_level,
            lang=lang,
            exposure_ctx=exposure_ctx,
            agent_id=agent_id,
        )
        self.backend.log_access(
            user_id=user_id,
            client_id=client_id,
            session_id=rec.session_id,
            tool_name="csk_open_session",
            entity_ids=[],
            exposure_applied="session",
        )
        msg = (
            f"Session opened for {app_id}@{app_version} (release {rec.release_id})."
            if digest_match
            else (
                f"Session opened with capability_digest mismatch "
                f"(app={capability_digest}, server={self.backend.capability_digest})."
            )
        )
        return self._envelope(
            rec,
            {
                "app_id": app_id,
                "app_version": app_version,
                "autonomy_level": autonomy_level,
                "lang": lang,
                "capability_digest_match": digest_match,
            },
            text=msg,
        )

    # 2. csk_observe
    def observe(
        self,
        session_id: str,
        observations: Mapping[str, Any],
        *,
        source: str = "app_state",
        evidence_ref: str | None = None,
        attested: bool = False,
    ) -> dict[str, Any]:
        """Record facts. ``attested`` is set by the transport, never from tool arguments."""
        if attested:
            if not evidence_ref:
                raise ValueError("Attested observations require an evidence_ref")
            source = ATTESTED_SOURCE
        elif source == ATTESTED_SOURCE:
            source = "agent"
        rec = self.backend.get_session(session_id)
        unknown_vars = [
            k for k in observations if k not in self.backend.vocabulary
        ]
        if unknown_vars:
            raise ValueError(f"Unknown state_vars in observations: {sorted(unknown_vars)}")
        self.backend.append_facts(
            session_id, observations, source=source, evidence_ref=evidence_ref
        )
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_observe",
            entity_ids=[],
            exposure_applied="session",
        )
        return self._envelope(
            rec,
            {
                "recorded_vars": sorted(observations.keys()),
                "fact_count": len(rec.facts),
            },
            text=f"Recorded {len(observations)} observation(s) in session state.",
        )

    # 3. csk_find_procedure
    def find_procedure(
        self,
        session_id: str,
        query: str,
        *,
        app_id: str | None = None,
        lang: str | None = None,
        limit: int = 5,
        detail_level: str = "standard",
    ) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        target_lang = lang or rec.lang
        target_app = app_id or rec.app_id
        hits = self.backend.search_entities(
            rec.exposure_ctx, query, kind="goal", lang=target_lang, limit=limit
        )
        all_methods = self.backend.list_entities(
            rec.exposure_ctx, kind="method", include_unredacted_internal=True
        )
        methods_by_goal: dict[str, list[dict[str, Any]]] = {}
        for m in all_methods:
            gid = str(m["body"]["goal_entity"])
            methods_by_goal.setdefault(gid, []).append(m)

        matches: list[dict[str, Any]] = []
        used_ids: list[str] = []
        for goal_ent, hit in hits:
            if target_app and target_app not in goal_ent.get("app_ids", []):
                continue
            gid = str(goal_ent["entity_id"])
            used_ids.append(gid)
            g_en, g_user = self._localize_field(goal_ent, "label", target_lang, str(goal_ent["label"]))
            m_list = []
            for m in methods_by_goal.get(gid, []):
                mid = str(m["entity_id"])
                used_ids.append(mid)
                m_en, m_user = self._localize_field(m, "label", target_lang, str(m["label"]))
                app_pred = m["body"].get("applicability")
                app_eval = (
                    evaluate_predicate(app_pred, rec.facts, self.backend.vocabulary).truth.value
                    if app_pred
                    else TruthValue.TRUE.value
                )
                m_list.append(
                    {
                        "method_id": mid,
                        "slug": m["slug"],
                        "label": m_en,
                        "user_label": m_user,
                        "applicability_truth": app_eval,
                        "step_count": len(m["body"].get("steps", [])),
                    }
                )
            matches.append(
                {
                    "goal_id": gid,
                    "slug": goal_ent["slug"],
                    "label": g_en,
                    "user_label": g_user,
                    "score": hit.score,
                    "channels": list(hit.channels),
                    "methods": m_list,
                }
            )
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_find_procedure",
            entity_ids=used_ids,
            exposure_applied="full",
        )
        return self._envelope(
            rec,
            {"query": query, "matches": matches},
            text=f"Found {len(matches)} matching goal(s) for query {query!r}.",
            detail_level=detail_level,
        )

    # 4. csk_plan
    def plan(
        self,
        session_id: str,
        target_id: str,
        *,
        autonomy_level: int | None = None,
        lang: str | None = None,
        detail_level: str = "standard",
    ) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        target_lang = lang or rec.lang
        eff_autonomy = autonomy_level if autonomy_level is not None else rec.autonomy_level

        method_ent: dict[str, Any] | None = None
        if target_id.startswith("MTH-"):
            method_ent = self.backend.get_entity(
                rec.exposure_ctx, target_id, include_unredacted_internal=True
            )
        elif target_id.startswith("GOL-"):
            methods = self.backend.list_entities(
                rec.exposure_ctx, kind="method", include_unredacted_internal=True
            )
            matching = [m for m in methods if m["body"].get("goal_entity") == target_id]
            if matching:
                method_ent = matching[0]
        if method_ent is None or method_ent["kind"] != "method":
            raise LookupError(f"No accessible method found for {target_id!r}")

        steps_out: list[dict[str, Any]] = []
        for raw_step in method_ent["body"]["steps"]:
            cap_ids = list(raw_step.get("capability_any_of", []))
            tools = [self._cap_tool_name(rec.exposure_ctx, cid) for cid in cap_ids]
            guard = raw_step.get("guard")
            guard_truth = (
                evaluate_predicate(guard, rec.facts, self.backend.vocabulary).truth.value
                if guard is not None
                else TruthValue.TRUE.value
            )
            steps_out.append(
                {
                    "step_id": raw_step["step_id"],
                    "step_kind": raw_step["step_kind"],
                    "intent": raw_step["intent"],
                    "capability_ids": cap_ids,
                    "tool_names": tools,
                    "guard_truth_now": guard_truth,
                    "requires_user_gate": raw_step["step_kind"] == "user_gate" or eff_autonomy < 1,
                }
            )

        sim = simulate_method_entity(method_ent, rec.facts, self.backend.vocabulary)
        plan_id = str(uuid.uuid4())
        plan_hash = _canonical_hash(
            {"method_id": method_ent["entity_id"], "steps": steps_out, "facts": rec.facts}
        )
        verdict = "valid" if sim.completed else "inconclusive"
        plan_record = {
            "plan_id": plan_id,
            "method_id": method_ent["entity_id"],
            "method_version": method_ent["version"],
            "goal_id": method_ent["body"]["goal_entity"],
            "steps": steps_out,
            "plan_hash": plan_hash,
            "verdict": verdict,
            "verdict_detail": {
                "completed": sim.completed,
                "blocked_at": sim.blocked_at,
                "missing_vars": list(sim.missing_vars),
            },
        }
        self.backend.save_plan(session_id, plan_record)
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_plan",
            entity_ids=[str(method_ent["entity_id"])],
            exposure_applied=str(method_ent["exposure"]),
        )
        m_en, m_user = self._localize_field(
            method_ent, "label", target_lang, str(method_ent["label"])
        )
        return self._envelope(
            rec,
            {
                "plan_id": plan_id,
                "plan_hash": plan_hash,
                "method_id": method_ent["entity_id"],
                "goal_id": method_ent["body"]["goal_entity"],
                "verdict": verdict,
                "simulation_completed": sim.completed,
                "steps": steps_out,
            },
            text=(
                f"Generated plan {plan_id} for {m_en} "
                f"({len(steps_out)} steps, simulation={'ok' if sim.completed else 'blocked'})."
            ),
            user_text=f"Plan {plan_id}: {m_user} ({len(steps_out)} steps).",
            detail_level=detail_level,
        )

    # 5. csk_next_actions
    def next_actions(
        self,
        session_id: str,
        *,
        plan_id: str | None = None,
        lang: str | None = None,
    ) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        if plan_id is not None:
            plan_rec = rec.plans.get(plan_id)
            if plan_rec is None:
                raise KeyError(f"Unknown plan_id {plan_id!r} in session")
        elif rec.plans:
            plan_rec = list(rec.plans.values())[-1]
        else:
            raise LookupError("No active plan in session; call csk_plan first.")

        method_ent = self.backend.get_entity(
            rec.exposure_ctx, str(plan_rec["method_id"]), include_unredacted_internal=True
        )
        assert method_ent is not None
        ready: list[dict[str, Any]] = []
        for raw_step in method_ent["body"]["steps"]:
            # Check if step's primary output effects are already satisfied in rec.facts
            effs = raw_step.get("effects", [])
            already_done = bool(effs) and all(
                rec.facts.get(e["var"]) == e.get("set") for e in effs if "set" in e
            )
            if already_done:
                continue
            guard = raw_step.get("guard")
            ev = (
                evaluate_predicate(guard, rec.facts, self.backend.vocabulary)
                if guard is not None
                else None
            )
            if ev is None or ev.truth == TruthValue.TRUE:
                cap_ids = list(raw_step.get("capability_any_of", []))
                ready.append(
                    {
                        "step_id": raw_step["step_id"],
                        "step_kind": raw_step["step_kind"],
                        "intent": raw_step["intent"],
                        "tool_names": [self._cap_tool_name(rec.exposure_ctx, cid) for cid in cap_ids],
                    }
                )
                break  # next deterministic step in sequence

        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_next_actions",
            entity_ids=[str(plan_rec["method_id"])],
            exposure_applied="full",
        )
        return self._envelope(
            rec,
            {"plan_id": plan_rec["plan_id"], "next_actions": ready},
            text=(
                f"Next step: {ready[0]['step_id']} ({ready[0]['intent']})."
                if ready
                else "All planned steps with declared effects are satisfied."
            ),
        )

    # 6. csk_validate_plan
    def validate_plan(
        self,
        session_id: str,
        *,
        plan_id: str | None = None,
        steps: Sequence[Mapping[str, Any]] | None = None,
        method_id: str | None = None,
    ) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        if plan_id is not None:
            plan_rec = rec.plans.get(plan_id)
            if plan_rec is None:
                raise KeyError(f"Unknown plan_id {plan_id!r}")
            target_method_id = str(plan_rec["method_id"])
            step_list = list(plan_rec["steps"])
        elif method_id is not None:
            target_method_id = method_id
            step_list = list(steps or [])
        else:
            raise ValueError("Provide either plan_id or method_id")

        method_ent = self.backend.get_entity(
            rec.exposure_ctx, target_method_id, include_unredacted_internal=True
        )
        if method_ent is None:
            raise LookupError(f"Method {target_method_id!r} not found")

        unresolved: list[dict[str, Any]] = []
        if steps is None:
            raw_steps = list(method_ent["body"]["steps"])
        else:
            raw_steps, unresolved = self._resolve_steps(rec.exposure_ctx, method_ent, steps)
        if plan_id is None:
            step_list = list(steps) if steps is not None else raw_steps
        sim = simulate_method_entity(
            {"body": {"steps": raw_steps}}, rec.facts, self.backend.vocabulary
        )
        # Only an unchanged issued plan says which tools will run; anything else is checked in full.
        planned_tools = (
            {str(t) for st in plan_rec["steps"] for t in st.get("tool_names", [])}
            if plan_id is not None and steps is None
            else None
        )
        safety_blocks = self._evaluate_scope_rules(
            rec, ("safety", "applicability"), rec.facts, tools=planned_tools
        )
        # Fail-closed (ADR-0003): an unevaluable blocking rule never yields "valid".
        blocking_rules = [r for r in safety_blocks if r["blocking"] and r["truth"] != "unknown"]
        pending_checks = [r for r in safety_blocks if r["blocking"] and r["truth"] == "unknown"]
        if not sim.completed or blocking_rules or unresolved or not step_list:
            verdict = "invalid"
        elif pending_checks:
            verdict = "inconclusive"
        else:
            verdict = "valid"

        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_validate_plan",
            entity_ids=[target_method_id],
            exposure_applied="full",
        )
        return self._envelope(
            rec,
            {
                "method_id": target_method_id,
                "step_count": len(step_list),
                "verdict": verdict,
                "simulation_completed": sim.completed,
                "blocked_at": sim.blocked_at,
                "blocking_rules": blocking_rules,
                "pending_runtime_checks": [r["rule_id"] for r in pending_checks],
                "unresolved_steps": unresolved,
            },
            text=f"Plan validation verdict: {verdict}.",
        )

    def _resolve_steps(
        self,
        ctx: ExposureContext,
        method_ent: Mapping[str, Any],
        steps: Sequence[Mapping[str, Any]],
    ) -> tuple[list[Mapping[str, Any]], list[dict[str, Any]]]:
        """Map caller-supplied steps onto the method's steps, by ``step_id`` or by tool name."""
        by_id: dict[str, Mapping[str, Any]] = {}
        by_tool: dict[str, Mapping[str, Any]] = {}
        tools_of: dict[str, set[str]] = {}
        for raw in method_ent["body"]["steps"]:
            sid = str(raw["step_id"])
            by_id[sid] = raw
            tools_of[sid] = {
                self._cap_tool_name(ctx, str(cid)) for cid in raw.get("capability_any_of", [])
            }
            for tool in tools_of[sid]:
                by_tool.setdefault(tool, raw)

        resolved: list[Mapping[str, Any]] = []
        unresolved: list[dict[str, Any]] = []
        for index, step in enumerate(steps):
            tools = list(step.get("tool_names") or [])
            if step.get("tool_name"):
                tools.append(step["tool_name"])
            step_id = step.get("step_id")
            match = by_id.get(str(step_id)) if step_id is not None else None
            reason = None
            if step_id is not None and match is None:
                reason = f"step_id {step_id!r} is not a step of {method_ent['entity_id']}"
            elif match is not None:
                foreign = sorted(set(tools) - tools_of[str(step_id)])
                if foreign:
                    reason = f"tools {foreign} do not belong to step {step_id!r}"
            elif not tools:
                reason = "step has neither step_id nor tool_names"
            else:
                candidates = [by_tool.get(str(t)) for t in tools]
                if any(c is None for c in candidates) or len({id(c) for c in candidates}) != 1:
                    reason = f"tools {tools} do not map to one step of {method_ent['entity_id']}"
                else:
                    match = candidates[0]
            if reason is not None or match is None:
                unresolved.append({"index": index, "reason": reason})
            else:
                resolved.append(match)
        return resolved, unresolved

    # 7. csk_check_step
    def check_step(
        self,
        session_id: str,
        step_id: str,
        *,
        plan_id: str | None = None,
        tool_name: str | None = None,
    ) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        plan_rec = (
            rec.plans.get(plan_id) if plan_id else (list(rec.plans.values())[-1] if rec.plans else None)
        )
        guard_ok = True
        missing_vars: list[str] = []
        if plan_rec is not None:
            method_ent = self.backend.get_entity(
                rec.exposure_ctx, str(plan_rec["method_id"]), include_unredacted_internal=True
            )
            if method_ent is not None:
                for raw_step in method_ent["body"]["steps"]:
                    if raw_step["step_id"] == step_id and raw_step.get("guard") is not None:
                        ev = evaluate_predicate(
                            raw_step["guard"], rec.facts, self.backend.vocabulary
                        )
                        guard_ok = ev.truth == TruthValue.TRUE
                        missing_vars = list(ev.missing_vars)
                        break

        # The tools of the step about to run. An unknown step leaves ``None``: every rule applies.
        tools: set[str] | None = None
        for planned in plan_rec["steps"] if plan_rec is not None else []:
            if planned["step_id"] == step_id:
                tools = set(planned.get("tool_names", []))
                if tool_name:
                    tools.add(tool_name)
        safety_results = self._evaluate_scope_rules(
            rec, ("safety", "precondition"), rec.facts, tools=tools
        )
        # Fail-closed: unknown safety/precondition rules (on_unknown block/ask) also block.
        blocking = [r for r in safety_results if r["blocking"]]
        allowed = guard_ok and not blocking
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_check_step",
            entity_ids=[],
            exposure_applied="eval_only",
        )
        return self._envelope(
            rec,
            {
                "step_id": step_id,
                "tool_name": tool_name,
                "allowed": allowed,
                "guard_satisfied": guard_ok,
                "missing_vars": missing_vars,
                "blocking_rules": blocking,
            },
            text=f"Step {step_id} check: {'allowed' if allowed else 'blocked'}.",
        )

    def _rule_spec_from_entity(self, ent: Mapping[str, Any]) -> RuleSpec:
        b = ent["body"]
        return RuleSpec(
            entity_id=str(ent["entity_id"]),
            version=str(ent["version"]),
            scope=RuleScope(str(b["scope"])),
            predicate=b["predicate"],
            on_true=str(b["on_true"]),
            on_false=str(b["on_false"]),
            on_unknown=OnUnknownPolicy(str(b["on_unknown"])),
            severity=Severity(str(b["severity"])),
            std_entity=str(b["std_entity"]) if b.get("std_entity") else None,
        )

    @staticmethod
    def _rule_applies_to_app(ent: Mapping[str, Any], app_id: str) -> bool:
        """Rules only apply to the applications they declare (empty means all)."""
        app_ids = ent.get("app_ids") or []
        return not app_ids or app_id in app_ids

    def _format_rule_result(
        self,
        ent: Mapping[str, Any],
        ev: RuleEvaluation,
        facts: Mapping[str, Any],
        lang: str,
    ) -> dict[str, Any]:
        exposure = str(ent["exposure"])
        b = ent["body"]
        tpl_en = str(b.get("message_template", ent["summary"]))
        _, tpl_user = self._localize_field(ent, "message_template", lang, tpl_en)
        fmt_ctx = _SafeFormatDict(facts)
        scope = str(b["scope"])
        if ev.truth == _TEMPLATE_TRUTH.get(scope, ev.truth):
            text_en = tpl_en.format_map(fmt_ctx)
            text_user = tpl_user.format_map(fmt_ctx)
        else:
            gated = scope in ("safety", "compliance")
            if ev.truth == TruthValue.TRUE:
                key = "satisfied" if gated else "triggered"
            elif ev.truth == TruthValue.FALSE:
                key = "violated" if gated else "not_triggered"
            else:
                key = "unknown"
            text_en, text_user = self._outcome_texts(
                ent, key, lang, facts, ev.action, ev.missing_vars
            )

        item: dict[str, Any] = {
            "rule_id": ev.entity_id,
            "version": ev.version,
            "exposure": exposure,
            "truth": ev.truth.value,
            "outcome": ev.outcome.value,
            "blocking": ev.blocking,
            "needs_input": ev.needs_input,
            "action": ev.action,
            "missing_vars": list(ev.missing_vars),
            "text": text_en,
            "user_text": text_user,
        }
        # Never expose threshold/predicate on eval_only rules (AGENTS §9)
        if exposure == "full":
            item["eval_tree"] = ev.eval_tree.to_dict()
        return item

    def _outcome_texts(
        self,
        ent: Mapping[str, Any],
        key: str,
        lang: str,
        facts: Mapping[str, Any],
        action: str,
        missing: Sequence[str],
    ) -> tuple[str, str]:
        label_en, label_user = self._localize_field(ent, "label", lang, str(ent["label"]))
        observed = ", ".join(
            f"{v}={facts[v]}" for v in _predicate_vars(ent["body"]["predicate"]) if v in facts
        )
        fields = {"observed": observed, "action": action, "missing": ", ".join(missing)}
        user_texts = _OUTCOME_TEXTS.get(lang, _OUTCOME_TEXTS["en"])
        return (
            _OUTCOME_TEXTS["en"][key].format(label=label_en, **fields),
            user_texts[key].format(label=label_user, **fields),
        )

    def _require_attestation(
        self,
        ent: Mapping[str, Any],
        item: dict[str, Any],
        unattested_now: set[str],
        facts: Mapping[str, Any],
        lang: str,
    ) -> list[str]:
        """Withhold a satisfied compliance rule whose inputs the application did not record."""
        if ent["body"]["scope"] != "compliance" or item["truth"] != TruthValue.TRUE.value:
            return []
        unattested = [v for v in _predicate_vars(ent["body"]["predicate"]) if v in unattested_now]
        if unattested:
            item["outcome"] = "blocked"
            item["blocking"] = True
            item["action"] = "require_app_evidence"
            item["text"], item["user_text"] = self._outcome_texts(
                ent, "unattested", lang, facts, "require_app_evidence", unattested
            )
        return unattested

    def _evaluate_scope_rules(
        self,
        rec: SessionRecord,
        scopes: Sequence[str],
        facts: Mapping[str, Any],
        *,
        rule_ids: Sequence[str] | None = None,
        standard_id: str | None = None,
        tools: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Evaluate the rules of ``scopes``. ``tools`` are those about to run; ``None`` means unknown."""
        all_rules = self.backend.list_entities(
            rec.exposure_ctx, kind="rule", include_unredacted_internal=True
        )
        results: list[dict[str, Any]] = []
        for ent in all_rules:
            eid = str(ent["entity_id"])
            if rule_ids is not None and eid not in rule_ids:
                continue
            b = ent["body"]
            if b["scope"] not in scopes:
                continue
            if not self._rule_applies_to_app(ent, rec.app_id):
                continue
            if standard_id is not None and b.get("std_entity") != standard_id:
                continue
            if not self._rule_gates(b, facts, tools):
                continue
            spec = self._rule_spec_from_entity(ent)
            ev = evaluate_rule(spec, facts, vocab=self.backend.vocabulary)
            self.backend.append_evaluation(
                rec.session_id,
                {
                    "rule_id": eid,
                    "rule_version": ent["version"],
                    "result": ev.truth.value,
                    "inputs": dict(facts),
                    "outcome": ev.outcome.value,
                },
            )
            results.append(self._format_rule_result(ent, ev, facts, rec.lang))
        return results

    def _rule_gates(
        self, body: Mapping[str, Any], facts: Mapping[str, Any], tools: set[str] | None
    ) -> bool:
        """Whether a rule applies here (ADR 0017). Left out only when that is certain."""
        before = body.get("applies_before")
        if before and tools is not None and not tools.intersection(before):
            return False
        when = body.get("applies_when")
        if when is None:
            return True
        return evaluate_predicate(when, facts, self.backend.vocabulary).truth != TruthValue.FALSE

    # 8. csk_evaluate
    def evaluate(
        self,
        session_id: str,
        *,
        standard_id: str | None = None,
        rule_ids: Sequence[str] | None = None,
        metrics: Mapping[str, Any] | None = None,
        lang: str | None = None,
    ) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        target_lang = lang or rec.lang
        merged_facts = {**rec.facts, **(dict(metrics) if metrics else {})}

        all_rules = self.backend.list_entities(
            rec.exposure_ctx, kind="rule", include_unredacted_internal=True
        )
        selected_entities = [
            e
            for e in all_rules
            if (rule_ids is None or e["entity_id"] in rule_ids)
            and self._rule_applies_to_app(e, rec.app_id)
            and (standard_id is None or e["body"].get("std_entity") == standard_id)
            and (rule_ids is not None or standard_id is not None or e["body"]["scope"] == "compliance")
        ]
        specs = [self._rule_spec_from_entity(e) for e in selected_entities]
        report = evaluate_compliance(specs, merged_facts, vocab=self.backend.vocabulary)
        unattested_now = (set(merged_facts) - rec.attested_vars) | set(metrics or {})
        unattested_vars: set[str] = set()
        formatted = []
        for ent, ev in zip(selected_entities, report.evaluations, strict=True):
            item = self._format_rule_result(ent, ev, merged_facts, target_lang)
            unattested_vars.update(
                self._require_attestation(ent, item, unattested_now, merged_facts, target_lang)
            )
            self.backend.append_evaluation(
                session_id,
                {
                    "rule_id": ev.entity_id,
                    "rule_version": ev.version,
                    "result": ev.truth.value,
                    "inputs": merged_facts,
                    "outcome": item["outcome"],
                },
            )
            formatted.append(item)

        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_evaluate",
            entity_ids=[str(e["entity_id"]) for e in selected_entities],
            exposure_applied="eval_only",
        )
        verdict = report.verdict.value
        if verdict == "PASS" and unattested_vars:
            verdict = "INCONCLUSIVE"
        return self._envelope(
            rec,
            {
                "standard_id": standard_id,
                "verdict": verdict,
                "evaluations": formatted,
                "missing_vars": list(report.missing_vars),
                "unattested_vars": sorted(unattested_vars),
            },
            text=f"Compliance evaluation verdict: {verdict} ({len(formatted)} rule(s) evaluated).",
        )

    # 9. csk_interpret
    def interpret(
        self,
        session_id: str,
        metrics: Mapping[str, Any] | None = None,
        *,
        lang: str | None = None,
    ) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        target_lang = lang or rec.lang
        merged_facts = {**rec.facts, **(dict(metrics) if metrics else {})}
        saved_lang = rec.lang
        rec.lang = target_lang
        try:
            findings = self._evaluate_scope_rules(
                rec, ("acceptance", "interpretation", "safety", "applicability"), merged_facts
            )
        finally:
            rec.lang = saved_lang

        triggered = [f for f in findings if f["truth"] == "true" or f["blocking"]]
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_interpret",
            entity_ids=[f["rule_id"] for f in findings],
            exposure_applied="eval_only",
        )
        return self._envelope(
            rec,
            {"findings": findings, "triggered_count": len(triggered)},
            text=f"Interpreted {len(findings)} rule(s); {len(triggered)} triggered or blocking.",
        )

    # 10. csk_diagnose
    def diagnose(
        self,
        session_id: str,
        query_or_symptom: str,
        *,
        lang: str | None = None,
        limit: int = 5,
    ) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        target_lang = lang or rec.lang
        hits = self.backend.search_entities(
            rec.exposure_ctx, query_or_symptom, kind="diagnostic", lang=target_lang, limit=limit
        )
        hypotheses: list[dict[str, Any]] = []
        eids: list[str] = []
        for ent, hit in hits:
            eid = str(ent["entity_id"])
            eids.append(eid)
            l_en, l_user = self._localize_field(ent, "label", target_lang, str(ent["label"]))
            hypotheses.append(
                {
                    "diagnostic_id": eid,
                    "slug": ent["slug"],
                    "label": l_en,
                    "user_label": l_user,
                    "score": hit.score,
                    "body": ent["body"],
                }
            )
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_diagnose",
            entity_ids=eids,
            exposure_applied="decision_only",
        )
        return self._envelope(
            rec,
            {"query": query_or_symptom, "hypotheses": hypotheses},
            text=f"Matched {len(hypotheses)} diagnostic hypothesis/es for {query_or_symptom!r}.",
        )

    # csk_deliberate (ADR 0008). Called by applications before an action, not by agents.
    def deliberate(
        self,
        session_id: str,
        action: str,
        *,
        observations: Mapping[str, Any] | None = None,
        resolutions: Mapping[str, str] | None = None,
        autonomous: bool = False,
    ) -> dict[str, Any]:
        """Decide whether ``action`` may run given the session facts and published decision points.

        Applications report everything they measure; names outside the closed vocabulary and
        values of the wrong type are dropped rather than rejected.
        """
        rec = self.backend.get_session(session_id)
        vocab = self.backend.vocabulary
        accepted = {
            k: v
            for k, v in (observations or {}).items()
            if k in vocab and vocab.validate_fact_value(k, v) is None
        }
        if accepted:
            self.backend.append_facts(session_id, accepted, source="app_state", evidence_ref=None)
            rec = self.backend.get_session(session_id)

        points = [
            DecisionPoint(
                entity_id=str(e["entity_id"]),
                label=str(e["label"]),
                spec=e["body"]["deliberation"],
                reveal_evidence=str(e["exposure"]) != "eval_only",
            )
            for e in self.backend.list_entities(
                rec.exposure_ctx, kind="diagnostic", include_unredacted_internal=True
            )
            if isinstance(e["body"].get("deliberation"), Mapping)
            and self._rule_applies_to_app(e, rec.app_id)
        ]
        result = deliberate_over(
            points,
            action=action,
            facts=rec.facts,
            vocab=vocab,
            resolutions=resolutions,
            autonomous=autonomous,
        )
        used = [d["decision_id"] for d in result["decisions"]] + [
            a["decision_id"] for a in result["applied"]
        ]
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_deliberate",
            entity_ids=used,
            exposure_applied="decision_only",
        )
        return self._envelope(
            rec,
            {**result, "recorded": len(accepted)},
            text=f"Deliberation before {action}: {result['verdict']}.",
        )

    def advance(
        self,
        session_id: str,
        *,
        goal: str | None = None,
        state: Mapping[str, Any] | None = None,
        event: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Next order of the acting loop (ADR 0018). ``state`` is ``None`` to start a run.

        The domain is compiled from the goals and methods of the release (ADR 0019).
        """
        rec = self.backend.get_session(session_id)
        vocab = self.backend.vocabulary
        event = dict(event or {})
        target = goal if state is None else state.get("goal")
        if not target:
            raise ValueError("A goal is required to start a run")
        entities = [
            e
            for kind in ("goal", "method", "rule", "capability")
            for e in self.backend.list_entities(rec.exposure_ctx, kind=kind, include_unredacted_internal=True)
        ]
        domain = compile_domain(entities, vocab, app_id=rec.app_id, goal=str(target))
        try:
            if state is None:
                reply = start_acting(domain, vocab, str(target), event.get("facts"))
            else:
                reply = advance_acting(domain, vocab, state, event)
        except (KeyError, IndexError, TypeError, AttributeError, StopIteration) as exc:
            raise ValueError(f"Malformed acting state or event: {exc!r}") from exc
        order = reply["order"]
        now = datetime.now(UTC).isoformat()
        for run in reply["state"].get("log") or []:
            for item in run["steps"]:
                item.setdefault("at", now)
        if order["kind"] in ("done", "failed", "error"):
            try:
                self._record_runs(session_id, domain, reply["state"])
            except Exception:  # the experience is secondary: never lose the order because of it
                _LOG.exception("Could not record the runs of session %s", session_id)
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_advance",
            entity_ids=[],
            exposure_applied="decision_only",
        )
        return self._envelope(rec, reply, text=f"Next order: {order['kind']}.")

    def _record_runs(self, session_id: str, domain: Mapping[str, Any], state: dict[str, Any]) -> None:
        """Keep each method tried as one execution of that method (ADR 0019).

        Like any outcome sent by an agent, it says what the application reported (ADR 0016). No arguments
        or state are stored: they hold paths.
        """
        rec = self.backend.get_session(session_id)
        conditions = [t["done"] for t in domain["tasks"].values() if "done" in t]
        relevant = {var for condition in conditions for var in extract_predicate_vars(condition)}
        quality = {
            name: float(value)
            for name, value in state["facts"].items()
            if name in relevant and isinstance(value, int | float) and not isinstance(value, bool)
        }
        for run in state["log"]:
            methods = domain["tasks"].get(run["task"], {}).get("methods", [])
            method = next((m for m in methods if m["id"] == run["method"]), None)
            if method is None:
                continue
            plan_id = str(uuid.uuid4())
            status = run["result"] or "abandoned"
            planned = [
                {"step_id": s["step_id"], "tool_names": [s["do"]], "capability_ids": [s["capability"]]}
                for s in method["steps"]
                if "do" in s
            ]
            rows: list[StepRunRow] = []
            for position, item in enumerate(run["steps"]):
                step = method["steps"][item["index"]]
                if "do" not in step:
                    continue
                # Acceptance is the observed condition of the goal, judged after the last step.
                last = position == len(run["steps"]) - 1
                verdict = {"completed": "passed", "failed": "failed"}.get(status) if last else None
                rows.append(
                    StepRunRow(
                        plan_id=plan_id,
                        step_id=step["step_id"],
                        attempt=1,
                        capability_id=step["capability"],
                        args={},
                        state_after={},
                        started_at=item["at"],
                        acceptance_result=verdict,
                    )
                )
            self.backend.save_plan(
                session_id,
                {
                    "plan_id": plan_id,
                    "method_id": method["entity_id"],
                    "method_version": method["version"],
                    "goal_id": run["task"],
                    "steps": planned,
                    "plan_hash": hashlib.sha256(plan_id.encode()).hexdigest(),
                    # Not simulated: the actor decides step by step.
                    "verdict": "inconclusive",
                    "verdict_detail": {"origin": "actor"},
                    "reported_status": status,
                },
            )
            self.backend.save_outcome(
                session_id, RuntimeRows((OutcomeRow(plan_id, status, quality),), tuple(rows))
            )
            self.backend.log_access(
                user_id=rec.user_id,
                client_id=rec.client_id,
                session_id=session_id,
                tool_name="csk_advance",
                entity_ids=[method["entity_id"]],
                exposure_applied="session",
            )
        state["log"] = []

    # 11. csk_report
    def report(
        self,
        session_id: str,
        *,
        template_id: str = "RPT-000001",
        lang: str | None = None,
    ) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        target_lang = lang or rec.lang
        tpl = self.backend.get_entity(
            rec.exposure_ctx, template_id, include_unredacted_internal=True
        )
        if tpl is None or tpl["kind"] != "report_template":
            raise LookupError(f"Report template {template_id!r} not found")

        sections_out: list[dict[str, Any]] = []
        for sec in tpl["body"]["sections"]:
            sec_metrics = {m: rec.facts.get(m) for m in sec.get("metrics", [])}
            # A verdict is only reported when the application recorded it.
            if "compliance_verdict" in sec_metrics and "compliance_verdict" not in rec.attested_vars:
                sec_metrics["compliance_verdict"] = None
            sections_out.append({"key": sec["key"], "metrics": sec_metrics})

        i18n_en = dict(tpl["body"].get("i18n_fields", {}))
        i18n_user: dict[str, str] = {}
        for k, v in i18n_en.items():
            _, localized = self._localize_field(tpl, k, target_lang, v)
            i18n_user[k] = localized

        l_en, l_user = self._localize_field(tpl, "label", target_lang, str(tpl["label"]))
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_report",
            entity_ids=[template_id],
            exposure_applied=str(tpl["exposure"]),
        )
        return self._envelope(
            rec,
            {
                "template_id": template_id,
                "sections": sections_out,
                "headings": i18n_en,
                "user_headings": i18n_user,
                "evaluation_count": len(rec.evaluations),
            },
            text=f"Generated report from {template_id}: {l_en}.",
            user_text=f"Report {template_id}: {l_user}.",
        )

    # 12. csk_lookup
    def lookup(
        self,
        session_id: str,
        query: str,
        *,
        kind: str | None = None,
        lang: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        target_lang = lang or rec.lang
        ranked = self.backend.search_entities(
            rec.exposure_ctx, query, kind=kind, lang=target_lang, limit=max(limit * 5, 50)
        )
        hits = [(e, h) for e, h in ranked if self._rule_applies_to_app(e, rec.app_id)][:limit]
        items: list[dict[str, Any]] = []
        eids: list[str] = []
        for ent, hit in hits:
            eid = str(ent["entity_id"])
            eids.append(eid)
            l_en, l_user = self._localize_field(ent, "label", target_lang, str(ent["label"]))
            item = {
                "entity_id": eid,
                "kind": ent["kind"],
                "slug": ent["slug"],
                "label": l_en,
                "user_label": l_user,
                "score": hit.score,
                "channels": list(hit.channels),
            }
            if (decision := public_decision(ent.get("body"))) is not None:
                item["decision"] = decision
            items.append(item)
        passages: list[dict[str, Any]] = []
        if kind in (None, "passage"):
            passages = self.backend.search_passages(rec.exposure_ctx, query, limit=min(limit, 5))
            eids.extend(p["chunk_id"] for p in passages)
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_lookup",
            entity_ids=eids,
            exposure_applied="full",
        )
        return self._envelope(
            rec,
            {"query": query, "results": items, "passages": passages},
            text=f"Found {len(items)} entity/ies and {len(passages)} literature passage(s) matching {query!r}.",
        )

    # 13. csk_get
    def get(
        self,
        session_id: str,
        entity_id: str,
        *,
        detail_level: str = "standard",
        lang: str | None = None,
    ) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        target_lang = lang or rec.lang
        if entity_id.startswith("DOC-"):
            doc = self.backend.get_document(rec.exposure_ctx, entity_id)
            if doc is None:
                raise LookupError(f"Document {entity_id!r} not found or not accessible")
            self.backend.log_access(
                user_id=rec.user_id,
                client_id=rec.client_id,
                session_id=session_id,
                tool_name="csk_get",
                entity_ids=[entity_id],
                exposure_applied="bounded",
            )
            return self._envelope(
                rec,
                {"document": doc},
                text=f"{entity_id}: {len(doc['sections'])} section(s). {doc['citation']}".strip(),
            )
        ent = self.backend.get_entity(rec.exposure_ctx, entity_id)
        if ent is None:
            raise LookupError(f"Entity {entity_id!r} not found or not accessible")

        l_en, l_user = self._localize_field(ent, "label", target_lang, str(ent["label"]))
        s_en, s_user = self._localize_field(ent, "summary", target_lang, str(ent["summary"]))
        ent_out = dict(ent)
        ent_out["user_label"] = l_user
        ent_out["user_summary"] = s_user
        if detail_level == "brief":
            ent_out.pop("body", None)

        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_get",
            entity_ids=[entity_id],
            exposure_applied=str(ent["exposure"]),
        )
        return self._envelope(
            rec,
            {"entity": ent_out},
            text=f"{entity_id}: {l_en} — {s_en}",
            user_text=f"{entity_id}: {l_user} — {s_user}",
            detail_level=detail_level,
        )

    # 14. csk_describe_vocabulary
    def describe_vocabulary(
        self,
        session_id: str,
        *,
        var_names: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        selected = (
            [self.backend.vocabulary.get(v) for v in var_names]
            if var_names is not None
            else [self.backend.vocabulary.get(v) for v in sorted(self.backend.vocabulary.names())]
        )
        items = [
            {
                "var_name": sv.var_name,
                "entity_id": sv.entity_id,
                "value_type": sv.value_type.value,
                "unit": sv.unit,
                "enum_values": list(sv.enum_values),
                "min_value": sv.min_value,
                "max_value": sv.max_value,
                "scope": sv.scope.value if sv.scope else None,
                "source": sv.source.value if sv.source else None,
            }
            for sv in selected
        ]
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_describe_vocabulary",
            entity_ids=[i["entity_id"] for i in items if i["entity_id"]],
            exposure_applied="full",
        )
        return self._envelope(
            rec,
            {"variables": items, "count": len(items)},
            text=f"Described {len(items)} vocabulary variable(s).",
        )

    # 15. csk_explain
    def explain(
        self,
        session_id: str,
        *,
        rule_id: str | None = None,
        plan_id: str | None = None,
        lang: str | None = None,
    ) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        target_lang = lang or rec.lang
        if rule_id is not None:
            ent = self.backend.get_entity(
                rec.exposure_ctx, rule_id, include_unredacted_internal=True
            )
            if ent is None or ent["kind"] != "rule":
                raise LookupError(f"Rule {rule_id!r} not found or not accessible")
            exposure = str(ent["exposure"])
            claims = []
            for clm_id in ent["body"].get("grounds", []):
                clm = self.backend.get_claim(str(clm_id))
                if clm is not None:
                    claims.append(
                        {
                            "claim_id": clm["claim_id"],
                            "statement": clm["statement"],
                            "locator": clm["locator"],
                            "verification_level": clm["verification_level"],
                        }
                    )
            ev = evaluate_rule(
                self._rule_spec_from_entity(ent), rec.facts, vocab=self.backend.vocabulary
            )
            formatted = self._format_rule_result(ent, ev, rec.facts, target_lang)
            self._require_attestation(
                ent, formatted, set(rec.facts) - rec.attested_vars, rec.facts, target_lang
            )
            self.backend.log_access(
                user_id=rec.user_id,
                client_id=rec.client_id,
                session_id=session_id,
                tool_name="csk_explain",
                entity_ids=[rule_id],
                exposure_applied=exposure,
            )
            return self._envelope(
                rec,
                {
                    "rule_id": rule_id,
                    "exposure": exposure,
                    "evaluation": formatted,
                    "grounding_claims": claims,
                },
                text=formatted["text"],
                user_text=formatted["user_text"],
            )

        if plan_id is not None:
            plan_rec = rec.plans.get(plan_id)
            if plan_rec is None:
                raise KeyError(f"Unknown plan_id {plan_id!r}")
            self.backend.log_access(
                user_id=rec.user_id,
                client_id=rec.client_id,
                session_id=session_id,
                tool_name="csk_explain",
                entity_ids=[str(plan_rec["method_id"])],
                exposure_applied="full",
            )
            return self._envelope(
                rec,
                {
                    "plan_id": plan_id,
                    "method_id": plan_rec["method_id"],
                    "verdict": plan_rec["verdict"],
                    "verdict_detail": plan_rec["verdict_detail"],
                },
                text=f"Plan {plan_id} uses {plan_rec['method_id']} with verdict {plan_rec['verdict']}.",
            )

        raise ValueError("Provide either rule_id or plan_id")

    # 17. csk_report_outcome
    def report_outcome(
        self,
        session_id: str,
        final_status: str,
        *,
        plan_id: str | None = None,
        steps: Sequence[Mapping[str, Any]] = (),
        quality: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Record how a plan of this session ended (ADR 0016). What it says is the agent's own report.

        Only a plan issued in this session can be reported, once, and only with its own steps and tools.
        Nothing is written unless the whole report is valid.
        """
        rec = self.backend.get_session(session_id)
        if plan_id is None:
            if not rec.plans:
                raise LookupError("No plan in session; call csk_plan first.")
            plan_id = list(rec.plans)[-1]
        plan_rec = rec.plans.get(plan_id)
        if plan_rec is None:
            raise KeyError(f"Unknown plan_id {plan_id!r} in session")
        if plan_rec.get("reported_status") is not None:
            raise ValueError(
                f"Plan {plan_id} was already reported as {plan_rec['reported_status']!r}; "
                "reports are not overwritten."
            )
        if final_status not in FINAL_STATUS.values():
            raise ValueError(f"final_status must be one of {sorted(FINAL_STATUS.values())}")

        planned = {str(s["step_id"]): s for s in plan_rec["steps"]}
        attempts: dict[str, int] = {}
        rows: list[StepRunRow] = []
        started_at = datetime.now(UTC).isoformat()
        for item in steps:
            step_id = str(item.get("step_id", ""))
            step = planned.get(step_id)
            if step is None:
                raise ValueError(f"Step {step_id!r} is not part of plan {plan_id}")
            tools = list(step.get("tool_names", []))
            caps = list(step.get("capability_ids", []))
            tool = item.get("tool_name")
            if tool is None and len(tools) == 1:
                tool = tools[0]
            if tool not in tools:
                raise ValueError(f"Step {step_id!r} needs tool_name, one of {tools}")
            acceptance = item.get("acceptance_result")
            if acceptance is not None and acceptance not in ACCEPTANCE_VALUES:
                raise ValueError(f"acceptance_result must be one of {ACCEPTANCE_VALUES}")
            attempts[step_id] = attempts.get(step_id, 0) + 1
            rows.append(
                StepRunRow(
                    plan_id=plan_id,
                    step_id=step_id,
                    attempt=attempts[step_id],
                    capability_id=caps[tools.index(tool)],
                    args={},
                    state_after={},
                    started_at=started_at,
                    acceptance_result=acceptance,
                )
            )
        numbers = {
            str(k): float(v)
            for k, v in (quality or {}).items()
            if isinstance(v, int | float) and not isinstance(v, bool)
        }
        self.backend.save_outcome(
            session_id, RuntimeRows((OutcomeRow(plan_id, final_status, numbers),), tuple(rows))
        )
        plan_rec["reported_status"] = final_status
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_report_outcome",
            entity_ids=[str(plan_rec["method_id"])],
            exposure_applied="session",
        )
        return self._envelope(
            rec,
            {
                "plan_id": plan_id,
                "method_id": plan_rec["method_id"],
                "final_status": final_status,
                "step_runs": len(rows),
            },
            text=f"Outcome of plan {plan_id} recorded as {final_status}.",
        )

    # 16. csk_close_session
    def close_session(self, session_id: str) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        self.backend.close_session(session_id)
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_close_session",
            entity_ids=[],
            exposure_applied="session",
        )
        return self._envelope(
            rec,
            {"closed": True},
            text=f"Session {session_id} closed.",
        )
