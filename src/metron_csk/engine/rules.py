"""Evaluating authored rules and wording their results."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from metron_csk.engine.core import EngineCore
from metron_csk.engine.store_backend import SessionRecord
from metron_csk.logic import (
    OnUnknownPolicy,
    RuleEvaluation,
    RuleScope,
    RuleSpec,
    Severity,
    TruthValue,
    evaluate_predicate,
    evaluate_rule,
)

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


class RuleSupport(EngineCore):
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
