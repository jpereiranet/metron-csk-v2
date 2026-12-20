"""Verdicts, interpretation, diagnosis, deliberation and explanations."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from metron_csk.engine.rules import RuleSupport
from metron_csk.logic import (
    evaluate_compliance,
    evaluate_rule,
)
from metron_csk.logic.deliberation import DecisionPoint
from metron_csk.logic.deliberation import deliberate as deliberate_over


class EvaluationTools(RuleSupport):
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
