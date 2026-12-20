"""Finding a procedure, planning it and checking its steps."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from metron_csk.engine.rules import RuleSupport
from metron_csk.logic import (
    TruthValue,
    evaluate_predicate,
)
from metron_csk.logic.method_simulation import simulate_method_entity
from metron_csk.store.exposure import ExposureContext


def _canonical_hash(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


class PlanningTools(RuleSupport):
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
