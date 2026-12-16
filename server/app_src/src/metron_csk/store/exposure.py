"""RLS session context and exposure enforcement helpers (design §14, AGENTS §9)."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

import psycopg

from metron_csk.logic import (
    OnUnknownPolicy,
    RuleEvaluation,
    RuleScope,
    RuleSpec,
    Severity,
    StateVocabulary,
    evaluate_rule,
)


@dataclass(frozen=True, slots=True)
class ExposureContext:
    """Caller security context passed to PostgreSQL RLS and service redaction."""

    channel: str = "production"
    allowed_visibilities: tuple[str, ...] = ("public",)
    allowed_modules: tuple[str, ...] = ()
    include_drafts: bool = False


def apply_db_security_context(cur: psycopg.Cursor[Any], ctx: ExposureContext) -> None:
    """Switch transaction role to non-superuser csk_service and bind RLS session settings."""
    cur.execute("SET LOCAL ROLE csk_service")
    cur.execute(
        """
        SELECT
          set_config('app.channel', %s, true),
          set_config('app.allowed_visibilities', %s, true),
          set_config('app.allowed_modules', %s, true),
          set_config('app.include_drafts', %s, true)
        """,
        (
            ctx.channel,
            ",".join(ctx.allowed_visibilities),
            ",".join(ctx.allowed_modules),
            "true" if ctx.include_drafts else "false",
        ),
    )


def public_decision(body: Any) -> dict[str, Any] | None:
    """What a decision point says to whoever has to decide: never its condition or its arguments."""
    spec = body.get("deliberation") if isinstance(body, Mapping) else None
    if not isinstance(spec, Mapping):
        return None
    out = {key: spec[key] for key in ("question", "rationale", "recommended") if key in spec}
    out["options"] = [
        {key: option[key] for key in ("id", "label", "actor") if key in option}
        for option in spec.get("options") or []
        if isinstance(option, Mapping)
    ]
    return out


def redact_entity_for_exposure(row: Mapping[str, Any]) -> dict[str, Any]:
    """Enforce exposure tier (full | bounded | decision_only | eval_only) on an entity row."""
    exposure = str(row["exposure"])
    out = dict(deepcopy(dict(row)))

    if exposure == "full":
        return out

    if exposure == "bounded":
        body = out.get("body")
        if isinstance(body, dict):
            bounded_body: dict[str, Any] = {}
            for key in ("grounds", "std_entity", "scope", "severity", "message_key"):
                if key in body:
                    bounded_body[key] = body[key]
            if (decision := public_decision(body)) is not None:
                bounded_body["deliberation"] = decision
            out["body"] = bounded_body
        return out

    if exposure == "decision_only":
        body = out.get("body")
        if isinstance(body, dict):
            dec_body: dict[str, Any] = {}
            for key in ("scope", "on_true", "on_false", "on_unknown", "severity", "message_key"):
                if key in body:
                    dec_body[key] = body[key]
            if (decision := public_decision(body)) is not None:
                dec_body["deliberation"] = decision
            out["body"] = dec_body
        return out

    if exposure == "eval_only":
        out["body"] = {"eval_only": True}
        return out

    raise ValueError(f"Unknown exposure level {exposure!r}")


def query_live_entities(
    conn: psycopg.Connection[Any],
    ctx: ExposureContext,
    *,
    kind: str | None = None,
    entity_id: str | None = None,
) -> list[dict[str, Any]]:
    """Query live entities through v_live under RLS and apply exposure redaction."""
    clauses = ["channel = %s"]
    params: list[Any] = [ctx.channel]
    if kind is not None:
        clauses.append("kind::text = %s")
        params.append(kind)
    if entity_id is not None:
        clauses.append("entity_id = %s")
        params.append(entity_id)

    where_sql = " AND ".join(clauses)
    sql = f"""
        SELECT channel, release_id, entity_id, kind::text AS kind, slug, version,
               canonical_lang, status::text AS status, visibility::text AS visibility,
               exposure::text AS exposure, app_ids, product_modules, domains,
               label, summary, body, review, ip_clearance
        FROM csk_core.v_live
        WHERE {where_sql}
        ORDER BY entity_id
    """

    with conn.transaction(), conn.cursor() as cur:
        apply_db_security_context(cur, ctx)
        try:
            rows = cur.execute(sql, params).fetchall()
            cols = [desc.name for desc in cur.description or ()]
        finally:
            cur.execute("RESET ROLE")

    results: list[dict[str, Any]] = []
    for row in rows:
        record = dict(zip(cols, row, strict=True))
        results.append(redact_entity_for_exposure(record))
    return results


def evaluate_rule_from_db(
    conn: psycopg.Connection[Any],
    ctx: ExposureContext,
    rule_entity_id: str,
    facts: Mapping[str, Any],
    vocab: StateVocabulary,
) -> dict[str, Any]:
    """Evaluate a live rule server-side under RLS, hiding predicate/threshold if eval_only."""
    with conn.transaction(), conn.cursor() as cur:
        apply_db_security_context(cur, ctx)
        try:
            row = cur.execute(
                """
                SELECT v.entity_id, v.version, v.exposure::text AS exposure,
                       r.scope, r.predicate, r.on_true, r.on_false, r.on_unknown,
                       r.severity, r.std_entity
                FROM csk_core.v_live v
                JOIN csk_logic.rules r
                  ON r.entity_id = v.entity_id AND r.version = v.version
                WHERE v.channel = %s AND v.entity_id = %s
                """,
                (ctx.channel, rule_entity_id),
            ).fetchone()
        finally:
            cur.execute("RESET ROLE")

    if row is None:
        raise LookupError(f"Rule '{rule_entity_id}' not found or not accessible in '{ctx.channel}'")

    eid, ver, exposure, scope, predicate, on_true, on_false, on_unknown, severity, std_entity = row
    spec = RuleSpec(
        entity_id=str(eid),
        version=str(ver),
        scope=RuleScope(str(scope)),
        predicate=predicate,
        on_true=str(on_true),
        on_false=str(on_false),
        on_unknown=OnUnknownPolicy(str(on_unknown)),
        severity=Severity(str(severity)),
        std_entity=str(std_entity) if std_entity is not None else None,
    )
    ev: RuleEvaluation = evaluate_rule(spec, facts, vocab=vocab)

    response: dict[str, Any] = {
        "entity_id": ev.entity_id,
        "version": ev.version,
        "exposure": str(exposure),
        "truth": ev.truth.value,
        "outcome": ev.outcome.value,
        "blocking": ev.blocking,
        "needs_input": ev.needs_input,
        "action": ev.action,
        "missing_vars": list(ev.missing_vars),
    }
    if exposure == "full":
        response["eval_tree"] = ev.eval_tree.to_dict()
    return response
