"""Reading the published knowledge."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from metron_csk.engine.rules import RuleSupport
from metron_csk.store.exposure import public_decision


class CatalogTools(RuleSupport):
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
