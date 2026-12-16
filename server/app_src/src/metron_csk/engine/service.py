"""Core Metron CSK v2 knowledge, planning, verification, and diagnostic engine (M6)."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from metron_csk.engine.store_backend import KnowledgeBackend, SessionRecord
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
from metron_csk.store.exposure import ExposureContext

_AUTONOMY_ORDER = {
    "read_only": 0,
    "user_gate": 1,
    "reversible": 2,
    "irreversible": 3,
}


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
    ) -> dict[str, Any]:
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

        sim = simulate_method_entity(method_ent, rec.facts, self.backend.vocabulary)
        safety_blocks = self._evaluate_scope_rules(rec, ("safety", "applicability"), rec.facts)
        # Fail-closed (ADR-0003): an unevaluable blocking rule never yields "valid".
        blocking_rules = [r for r in safety_blocks if r["blocking"] and r["truth"] != "unknown"]
        pending_checks = [r for r in safety_blocks if r["blocking"] and r["truth"] == "unknown"]
        if not sim.completed or blocking_rules:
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
            },
            text=f"Plan validation verdict: {verdict}.",
        )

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

        safety_results = self._evaluate_scope_rules(rec, ("safety", "precondition"), rec.facts)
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
        text_en = tpl_en.format_map(fmt_ctx)
        text_user = tpl_user.format_map(fmt_ctx)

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

    def _evaluate_scope_rules(
        self,
        rec: SessionRecord,
        scopes: Sequence[str],
        facts: Mapping[str, Any],
        *,
        rule_ids: Sequence[str] | None = None,
        standard_id: str | None = None,
    ) -> list[dict[str, Any]]:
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
        formatted = []
        for ent, ev in zip(selected_entities, report.evaluations, strict=True):
            self.backend.append_evaluation(
                session_id,
                {
                    "rule_id": ev.entity_id,
                    "rule_version": ev.version,
                    "result": ev.truth.value,
                    "inputs": merged_facts,
                    "outcome": ev.outcome.value,
                },
            )
            formatted.append(self._format_rule_result(ent, ev, merged_facts, target_lang))

        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_evaluate",
            entity_ids=[str(e["entity_id"]) for e in selected_entities],
            exposure_applied="eval_only",
        )
        verdict = report.verdict.value
        return self._envelope(
            rec,
            {
                "standard_id": standard_id,
                "verdict": verdict,
                "evaluations": formatted,
                "missing_vars": list(report.missing_vars),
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
        hits = self.backend.search_entities(
            rec.exposure_ctx, query, kind=kind, lang=target_lang, limit=limit
        )
        items: list[dict[str, Any]] = []
        eids: list[str] = []
        for ent, hit in hits:
            eid = str(ent["entity_id"])
            eids.append(eid)
            l_en, l_user = self._localize_field(ent, "label", target_lang, str(ent["label"]))
            items.append(
                {
                    "entity_id": eid,
                    "kind": ent["kind"],
                    "slug": ent["slug"],
                    "label": l_en,
                    "user_label": l_user,
                    "score": hit.score,
                    "channels": list(hit.channels),
                }
            )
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
