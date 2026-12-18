"""Storage backends (in-memory validated bundle & PostgreSQL 17 with RLS) for M6 engine."""

from __future__ import annotations

import json
import os
import uuid
import weakref
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from psycopg_pool import ConnectionPool

from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.engine.retrieval import RetrievalHit, hybrid_search_entities, tokenize
from metron_csk.logic import StateVar, StateVocabulary, ValueType, VarScope, VarSource
from metron_csk.mining.outcomes import RuntimeRows
from metron_csk.store.experience import record_runtime_rows
from metron_csk.store.exposure import (
    ExposureContext,
    apply_db_security_context,
    redact_entity_for_exposure,
)

ATTESTED_SOURCE = "app_attested"


def _set_attestation(rec: SessionRecord, var_name: str, source: str | None) -> None:
    """The latest write decides: an unattested value voids an earlier attestation."""
    if source == ATTESTED_SOURCE:
        rec.attested_vars.add(var_name)
    else:
        rec.attested_vars.discard(var_name)


@dataclass(slots=True)
class SessionRecord:
    session_id: str
    user_subject: str
    user_id: str
    client_id: str
    role: str
    app_id: str
    app_version: str
    capability_digest: str
    release_id: str
    autonomy_level: int
    lang: str
    exposure_ctx: ExposureContext
    closed: bool = False
    facts: dict[str, Any] = field(default_factory=dict)
    # Variables whose current value was recorded by the application itself (ADR 0007).
    attested_vars: set[str] = field(default_factory=set)
    plans: dict[str, dict[str, Any]] = field(default_factory=dict)
    evaluations: list[dict[str, Any]] = field(default_factory=list)


class KnowledgeBackend(Protocol):
    """Storage interface used by MetronEngine (in-memory bundle or PostgreSQL)."""

    @property
    def release_id(self) -> str: ...

    @property
    def capability_digest(self) -> str: ...

    @property
    def vocabulary(self) -> StateVocabulary: ...

    def create_session(
        self,
        *,
        user_subject: str,
        user_id: str,
        client_id: str,
        role: str,
        app_id: str,
        app_version: str,
        capability_digest: str,
        autonomy_level: int,
        lang: str,
        exposure_ctx: ExposureContext,
        agent_id: str | None = None,
    ) -> SessionRecord: ...

    def get_session(self, session_id: str) -> SessionRecord: ...

    def append_facts(
        self,
        session_id: str,
        facts: Mapping[str, Any],
        *,
        source: str | None = None,
        evidence_ref: str | None = None,
    ) -> None: ...

    def save_plan(self, session_id: str, plan_record: Mapping[str, Any]) -> None: ...

    def save_outcome(self, session_id: str, rows: RuntimeRows) -> None:
        """Record how a plan of this session ended (K5 experience, ADR 0016). Insert only."""
        ...

    def append_evaluation(self, session_id: str, eval_record: Mapping[str, Any]) -> None: ...

    def log_access(
        self,
        *,
        user_id: str,
        client_id: str,
        session_id: str | None,
        tool_name: str,
        entity_ids: Sequence[str],
        exposure_applied: str,
        duration_ms: int = 0,
    ) -> None: ...

    def close_session(self, session_id: str) -> None: ...

    def list_entities(
        self,
        ctx: ExposureContext,
        *,
        kind: str | None = None,
        include_unredacted_internal: bool = False,
    ) -> list[dict[str, Any]]: ...

    def get_entity(
        self,
        ctx: ExposureContext,
        entity_id: str,
        *,
        include_unredacted_internal: bool = False,
    ) -> dict[str, Any] | None: ...

    def get_translation(
        self, entity_id: str, version: str, field_name: str, lang: str
    ) -> str | None: ...

    def get_claim(self, claim_id: str) -> dict[str, Any] | None: ...

    def search_passages(
        self, ctx: ExposureContext, query: str, *, limit: int = 5
    ) -> list[dict[str, Any]]: ...

    def get_document(self, ctx: ExposureContext, document_id: str) -> dict[str, Any] | None: ...

    def search_entities(
        self,
        ctx: ExposureContext,
        query: str,
        *,
        kind: str | None = None,
        lang: str = "en",
        limit: int = 10,
    ) -> list[tuple[dict[str, Any], RetrievalHit]]: ...


def _is_auto_approved(frontmatter: Any) -> bool:
    approval = frontmatter.get("approval") if isinstance(frontmatter, Mapping) else None
    return isinstance(approval, Mapping) and approval.get("mode") == "auto_dev"


def _passage(chunk: Mapping[str, Any], doc: Mapping[str, Any], score: float) -> dict[str, Any]:
    fm = doc.get("frontmatter") or {}
    return {
        "chunk_id": str(chunk["chunk_id"]),
        "document_id": str(chunk["document_id"]),
        "anchor_id": str(chunk["anchor_id"]),
        "heading": chunk.get("heading"),
        "excerpt": str(chunk["content"])[:900],
        "citation": str((fm.get("upstream_origin") or {}).get("citation") or ""),
        "verification_level": str(doc.get("verification_level") or ""),
        "score": round(score, 4),
    }


def _document_view(doc: Mapping[str, Any], chunks: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    fm = doc.get("frontmatter") or {}
    return {
        "document_id": str(doc["document_id"]),
        "version": str(doc["version"]),
        "verification_level": str(doc.get("verification_level") or ""),
        "citation": str((fm.get("upstream_origin") or {}).get("citation") or ""),
        "approval": fm.get("approval"),
        "sections": [
            {"anchor_id": str(c["anchor_id"]), "heading": c.get("heading"), "content": str(c["content"])}
            for c in chunks
        ],
    }


class InMemoryBundleBackend:
    """Deterministic in-memory backend backed by a validated release bundle."""

    def __init__(
        self,
        bundle: Mapping[str, Any],
        vocab: StateVocabulary | None = None,
    ) -> None:
        self.runtime_rows: list[RuntimeRows] = []
        self._bundle = dict(deepcopy(dict(bundle)))
        self._release_id = str(self._bundle["release_id"])
        self._capability_digest = str(self._bundle.get("capability_digest") or "")
        self._entities: list[dict[str, Any]] = list(self._bundle.get("entities", []))
        self._entity_by_id: dict[str, dict[str, Any]] = {
            str(e["entity_id"]): e for e in self._entities
        }
        self._relations: list[dict[str, Any]] = list(self._bundle.get("relations", []))
        self._claims_by_id: dict[str, dict[str, Any]] = {
            str(c["claim_id"]): c for c in self._bundle.get("claims", [])
        }
        self._translations: dict[tuple[str, str, str, str], str] = {}
        self._tr_search_by_lang: dict[str, dict[str, dict[str, str]]] = {}
        for tr in self._bundle.get("translations", []):
            key = (str(tr["entity_id"]), str(tr["version"]), str(tr["field"]), str(tr["lang"]))
            self._translations[key] = str(tr["text"])
            by_ent = self._tr_search_by_lang.setdefault(str(tr["lang"]), {}).setdefault(
                str(tr["entity_id"]), {}
            )
            by_ent[str(tr["field"])] = str(tr["text"])

        if vocab is not None:
            self._vocab = vocab
        else:
            svs: list[StateVar] = []
            for ent in self._entities:
                if ent["kind"] != "variable":
                    continue
                b = ent["body"]
                svs.append(
                    StateVar(
                        var_name=str(b["var_name"]),
                        value_type=ValueType(str(b["value_type"])),
                        enum_values=tuple(str(x) for x in b.get("enum_values", []) or []),
                        unit=b.get("unit"),
                        min_value=b.get("min_value"),
                        max_value=b.get("max_value"),
                        scope=VarScope(str(b["scope"])) if b.get("scope") else None,
                        source=VarSource(str(b["source"])) if b.get("source") else None,
                        entity_id=str(ent["entity_id"]),
                    )
                )
            self._vocab = StateVocabulary(svs)

        self._sessions: dict[str, SessionRecord] = {}
        self.access_log: list[dict[str, Any]] = []

    @classmethod
    def from_json_files(
        cls,
        bundle_path: Path,
        vocab_path: Path | None = None,
    ) -> InMemoryBundleBackend:
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        vocab = None
        if vocab_path is not None:
            vocab, _ = load_vocabulary_yaml(vocab_path)
        return cls(bundle, vocab=vocab)

    @property
    def release_id(self) -> str:
        return self._release_id

    @property
    def capability_digest(self) -> str:
        return self._capability_digest

    @property
    def vocabulary(self) -> StateVocabulary:
        return self._vocab

    def _is_visible(self, ent: Mapping[str, Any], ctx: ExposureContext) -> bool:
        if not ctx.include_drafts and str(ent["status"]) not in {"reviewed", "published"}:
            return False
        if str(ent["visibility"]) not in ctx.allowed_visibilities:
            return False
        # Mirrors csk_gov.entity_version_accessible: no declared module means unrestricted.
        ent_modules = set(ent.get("product_modules", []))
        return not ent_modules or bool(ent_modules.intersection(ctx.allowed_modules))

    def create_session(
        self,
        *,
        user_subject: str,
        user_id: str,
        client_id: str,
        role: str,
        app_id: str,
        app_version: str,
        capability_digest: str,
        autonomy_level: int,
        lang: str,
        exposure_ctx: ExposureContext,
        agent_id: str | None = None,
    ) -> SessionRecord:
        sid = str(uuid.uuid4())
        rec = SessionRecord(
            session_id=sid,
            user_subject=user_subject,
            user_id=user_id,
            client_id=client_id,
            role=role,
            app_id=app_id,
            app_version=app_version,
            capability_digest=capability_digest,
            release_id=self._release_id,
            autonomy_level=autonomy_level,
            lang=lang,
            exposure_ctx=exposure_ctx,
        )
        self._sessions[sid] = rec
        return rec

    def get_session(self, session_id: str) -> SessionRecord:
        rec = self._sessions.get(session_id)
        if rec is None:
            raise KeyError(f"Unknown session_id: {session_id!r}")
        if rec.closed:
            raise ValueError(f"Session {session_id!r} is already closed")
        return rec

    def append_facts(
        self,
        session_id: str,
        facts: Mapping[str, Any],
        *,
        source: str | None = None,
        evidence_ref: str | None = None,
    ) -> None:
        rec = self.get_session(session_id)
        for k, v in facts.items():
            rec.facts[k] = deepcopy(v)
            _set_attestation(rec, k, source)

    def save_plan(self, session_id: str, plan_record: Mapping[str, Any]) -> None:
        rec = self.get_session(session_id)
        rec.plans[str(plan_record["plan_id"])] = dict(deepcopy(dict(plan_record)))

    def save_outcome(self, session_id: str, rows: RuntimeRows) -> None:
        self.get_session(session_id)
        self.runtime_rows.append(rows)

    def append_evaluation(self, session_id: str, eval_record: Mapping[str, Any]) -> None:
        rec = self.get_session(session_id)
        rec.evaluations.append(dict(deepcopy(dict(eval_record))))

    def log_access(
        self,
        *,
        user_id: str,
        client_id: str,
        session_id: str | None,
        tool_name: str,
        entity_ids: Sequence[str],
        exposure_applied: str,
        duration_ms: int = 0,
    ) -> None:
        self.access_log.append(
            {
                "accessed_at": datetime.now(UTC).isoformat(),
                "user_id": user_id,
                "client_id": client_id,
                "session_id": session_id,
                "tool_name": tool_name,
                "entity_ids": list(entity_ids),
                "exposure_applied": exposure_applied,
                "duration_ms": duration_ms,
            }
        )

    def close_session(self, session_id: str) -> None:
        rec = self.get_session(session_id)
        rec.closed = True

    def list_entities(
        self,
        ctx: ExposureContext,
        *,
        kind: str | None = None,
        include_unredacted_internal: bool = False,
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for ent in self._entities:
            if kind is not None and ent["kind"] != kind:
                continue
            if not self._is_visible(ent, ctx):
                continue
            out.append(
                dict(deepcopy(ent))
                if include_unredacted_internal
                else redact_entity_for_exposure(ent)
            )
        return out

    def get_entity(
        self,
        ctx: ExposureContext,
        entity_id: str,
        *,
        include_unredacted_internal: bool = False,
    ) -> dict[str, Any] | None:
        ent = self._entity_by_id.get(entity_id)
        if ent is None or not self._is_visible(ent, ctx):
            return None
        return dict(deepcopy(ent)) if include_unredacted_internal else redact_entity_for_exposure(ent)

    def get_translation(
        self, entity_id: str, version: str, field_name: str, lang: str
    ) -> str | None:
        return self._translations.get((entity_id, version, field_name, lang))

    def _visible_documents(self, ctx: ExposureContext) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for doc in self._bundle.get("documents", []):
            if str(doc["status"]) not in {"reviewed", "published"} and not ctx.include_drafts:
                continue
            if str(doc["visibility"]) not in ctx.allowed_visibilities:
                continue
            modules = set(doc.get("product_modules") or [])
            if modules and not modules & set(ctx.allowed_modules):
                continue
            if ctx.channel == "production" and _is_auto_approved(doc.get("frontmatter")):
                continue
            out[str(doc["document_id"])] = dict(doc)
        return out

    def search_passages(
        self, ctx: ExposureContext, query: str, *, limit: int = 5
    ) -> list[dict[str, Any]]:
        docs = self._visible_documents(ctx)
        q_tokens = set(tokenize(query))
        scored: list[tuple[float, str, dict[str, Any]]] = []
        for ch in self._bundle.get("chunks", []):
            doc = docs.get(str(ch["document_id"]))
            if doc is None or str(doc["version"]) != str(ch["doc_version"]) or not q_tokens:
                continue
            found = q_tokens & set(tokenize(f"{ch.get('heading') or ''} {ch['content']}"))
            if found:
                score = len(found) / len(q_tokens)
                scored.append((score, str(ch["chunk_id"]), _passage(ch, doc, score)))
        scored.sort(key=lambda t: (-t[0], t[1]))
        return [p for _, _, p in scored[:limit]]

    def get_document(self, ctx: ExposureContext, document_id: str) -> dict[str, Any] | None:
        doc = self._visible_documents(ctx).get(document_id)
        if doc is None:
            return None
        chunks = sorted(
            (
                c
                for c in self._bundle.get("chunks", [])
                if str(c["document_id"]) == document_id and str(c["doc_version"]) == str(doc["version"])
            ),
            key=lambda c: int(c["ordinal"]),
        )
        return _document_view(doc, chunks)

    def get_claim(self, claim_id: str) -> dict[str, Any] | None:
        clm = self._claims_by_id.get(claim_id)
        return dict(deepcopy(clm)) if clm is not None else None

    def search_entities(
        self,
        ctx: ExposureContext,
        query: str,
        *,
        kind: str | None = None,
        lang: str = "en",
        limit: int = 10,
    ) -> list[tuple[dict[str, Any], RetrievalHit]]:
        visible = self.list_entities(ctx, kind=kind)
        hits = hybrid_search_entities(
            query,
            visible,
            self._relations,
            translations_by_entity=self._tr_search_by_lang.get(lang),
            kind=kind,
            limit=limit,
        )
        by_id = {str(e["entity_id"]): e for e in visible}
        return [(by_id[h.entity_id], h) for h in hits if h.entity_id in by_id]


class PostgresBackend:
    """PostgreSQL 17 backend with real RLS (csk_service) and append-only runtime tables."""

    def __init__(self, database_url: str, vocab_path: Path, channel: str = "production") -> None:
        self._dsn = database_url
        self._channel = channel
        # Pooled connections: one TCP/TLS handshake per request is prohibitive on a remote DB.
        self._pool = ConnectionPool(
            database_url,
            min_size=1,
            max_size=int(os.environ.get("METRON_CSK_DB_POOL_MAX", "10")),
            check=ConnectionPool.check_connection,
            open=True,
        )
        weakref.finalize(self, self._pool.close)
        self._tr_search_cache: dict[str, dict[str, dict[str, str]]] = {}
        yaml_vocab, _ = load_vocabulary_yaml(vocab_path)
        self._sessions: dict[str, SessionRecord] = {}
        self._release_id, self._capability_digest = self._load_channel_meta()
        self._vocab = self._with_release_variables(yaml_vocab)

    def _with_release_variables(self, base: StateVocabulary) -> StateVocabulary:
        """Add the variables published in the live release (e.g. generated ``finding.*`` facts).

        Declarations from the vocabulary file take precedence over a published one of the same name.
        """
        ctx = ExposureContext(
            channel=self._channel, allowed_visibilities=("public",), allowed_modules=()
        )
        merged = {name: base.require(name) for name in base.names()}
        for ent in self.list_entities(ctx, kind="variable", include_unredacted_internal=True):
            body = ent["body"]
            name = str(body["var_name"])
            if name in merged:
                continue
            merged[name] = StateVar(
                var_name=name,
                value_type=ValueType(str(body["value_type"])),
                enum_values=tuple(str(x) for x in body.get("enum_values", []) or []),
                unit=body.get("unit"),
                min_value=body.get("min_value"),
                max_value=body.get("max_value"),
                entity_id=str(ent["entity_id"]),
            )
        return StateVocabulary(merged.values())

    def _load_channel_meta(self) -> tuple[str, str]:
        with self._pool.connection() as conn, conn.cursor() as cur:
            row = cur.execute(
                """
                SELECT r.release_id, COALESCE(r.capability_digest, '')
                FROM csk_core.channel_pointers cp
                JOIN csk_core.releases r ON r.release_id = cp.release_id
                WHERE cp.channel = %s
                """,
                (self._channel,),
            ).fetchone()
            if row is None:
                raise RuntimeError(f"No release published on channel {self._channel!r}")
            return str(row[0]), str(row[1])

    def close(self) -> None:
        """Close the connection pool."""
        self._pool.close()

    @property
    def release_id(self) -> str:
        return self._release_id

    @property
    def capability_digest(self) -> str:
        return self._capability_digest

    @property
    def vocabulary(self) -> StateVocabulary:
        return self._vocab

    def create_session(
        self,
        *,
        user_subject: str,
        user_id: str,
        client_id: str,
        role: str,
        app_id: str,
        app_version: str,
        capability_digest: str,
        autonomy_level: int,
        lang: str,
        exposure_ctx: ExposureContext,
        agent_id: str | None = None,
    ) -> SessionRecord:
        sid = str(uuid.uuid4())
        with self._pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            apply_db_security_context(cur, exposure_ctx)
            try:
                cur.execute(
                    """
                    INSERT INTO csk_runtime.sessions
                      (session_id, user_id, client_id, agent_id, app_id, app_version,
                       capability_digest, release_id, autonomy_level)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        sid,
                        user_id,
                        client_id,
                        agent_id,
                        app_id,
                        app_version,
                        capability_digest,
                        self._release_id,
                        autonomy_level,
                    ),
                )
            finally:
                cur.execute("RESET ROLE")
        rec = SessionRecord(
            session_id=sid,
            user_subject=user_subject,
            user_id=user_id,
            client_id=client_id,
            role=role,
            app_id=app_id,
            app_version=app_version,
            capability_digest=capability_digest,
            release_id=self._release_id,
            autonomy_level=autonomy_level,
            lang=lang,
            exposure_ctx=exposure_ctx,
        )
        self._sessions[sid] = rec
        return rec

    def get_session(self, session_id: str) -> SessionRecord:
        rec = self._sessions.get(session_id)
        if rec is None:
            raise KeyError(f"Unknown session_id: {session_id!r}")
        if rec.closed:
            raise ValueError(f"Session {session_id!r} is already closed")
        return rec

    def append_facts(
        self,
        session_id: str,
        facts: Mapping[str, Any],
        *,
        source: str | None = None,
        evidence_ref: str | None = None,
    ) -> None:
        rec = self.get_session(session_id)
        with self._pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            apply_db_security_context(cur, rec.exposure_ctx)
            try:
                for var_name, value in facts.items():
                    cur.execute(
                        """
                        INSERT INTO csk_runtime.facts
                          (session_id, var_name, value, source, evidence_ref)
                        VALUES (%s, %s, %s::jsonb, %s, %s)
                        """,
                        (session_id, var_name, json.dumps(value), source, evidence_ref),
                    )
                    rec.facts[var_name] = deepcopy(value)
                    _set_attestation(rec, var_name, source)
            finally:
                cur.execute("RESET ROLE")

    def save_plan(self, session_id: str, plan_record: Mapping[str, Any]) -> None:
        rec = self.get_session(session_id)
        with self._pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            apply_db_security_context(cur, rec.exposure_ctx)
            try:
                cur.execute(
                    """
                    INSERT INTO csk_runtime.plans
                      (plan_id, session_id, method_id, method_version, release_id,
                       plan, plan_hash, verdict, verdict_detail)
                    VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s::jsonb)
                    """,
                    (
                        plan_record["plan_id"],
                        session_id,
                        plan_record["method_id"],
                        plan_record["method_version"],
                        self._release_id,
                        json.dumps(plan_record["steps"]),
                        plan_record["plan_hash"],
                        plan_record["verdict"],
                        json.dumps(plan_record.get("verdict_detail", {})),
                    ),
                )
            finally:
                cur.execute("RESET ROLE")
        rec.plans[str(plan_record["plan_id"])] = dict(deepcopy(dict(plan_record)))

    def save_outcome(self, session_id: str, rows: RuntimeRows) -> None:
        rec = self.get_session(session_id)
        with self._pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            apply_db_security_context(cur, rec.exposure_ctx)
            try:
                record_runtime_rows(cur, rows)
            finally:
                cur.execute("RESET ROLE")

    def append_evaluation(self, session_id: str, eval_record: Mapping[str, Any]) -> None:
        rec = self.get_session(session_id)
        with self._pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            apply_db_security_context(cur, rec.exposure_ctx)
            try:
                cur.execute(
                    """
                    INSERT INTO csk_runtime.evaluations
                      (session_id, plan_id, rule_id, rule_version, result, inputs, outcome)
                    VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)
                    """,
                    (
                        session_id,
                        eval_record.get("plan_id"),
                        eval_record["rule_id"],
                        eval_record["rule_version"],
                        eval_record["result"],
                        json.dumps(eval_record["inputs"]),
                        eval_record["outcome"],
                    ),
                )
            finally:
                cur.execute("RESET ROLE")
        rec.evaluations.append(dict(deepcopy(dict(eval_record))))

    def log_access(
        self,
        *,
        user_id: str,
        client_id: str,
        session_id: str | None,
        tool_name: str,
        entity_ids: Sequence[str],
        exposure_applied: str,
        duration_ms: int = 0,
    ) -> None:
        with self._pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute("SET LOCAL ROLE csk_service")
            try:
                cur.execute(
                    """
                    INSERT INTO csk_gov.access_log
                      (user_id, client_id, session_id, tool_name, entity_ids, exposure_applied, duration_ms)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        user_id,
                        client_id,
                        session_id,
                        tool_name,
                        list(entity_ids),
                        exposure_applied,
                        duration_ms,
                    ),
                )
            finally:
                cur.execute("RESET ROLE")

    def close_session(self, session_id: str) -> None:
        rec = self.get_session(session_id)
        rec.closed = True

    def list_entities(
        self,
        ctx: ExposureContext,
        *,
        kind: str | None = None,
        include_unredacted_internal: bool = False,
    ) -> list[dict[str, Any]]:
        clauses = ["channel = %s"]
        params: list[Any] = [ctx.channel]
        if kind is not None:
            clauses.append("kind::text = %s")
            params.append(kind)
        sql = f"""
            SELECT entity_id, kind::text AS kind, slug, version, canonical_lang,
                   status::text AS status, visibility::text AS visibility,
                   exposure::text AS exposure, app_ids, product_modules, domains,
                   label, summary, body, review, ip_clearance
            FROM csk_core.v_live
            WHERE {" AND ".join(clauses)}
            ORDER BY entity_id
        """
        with self._pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            apply_db_security_context(cur, ctx)
            try:
                rows = cur.execute(sql, params).fetchall()
                cols = [d.name for d in cur.description or ()]
            finally:
                cur.execute("RESET ROLE")
        out: list[dict[str, Any]] = []
        for row in rows:
            rec = dict(zip(cols, row, strict=True))
            out.append(rec if include_unredacted_internal else redact_entity_for_exposure(rec))
        return out

    def get_entity(
        self,
        ctx: ExposureContext,
        entity_id: str,
        *,
        include_unredacted_internal: bool = False,
    ) -> dict[str, Any] | None:
        sql = """
            SELECT entity_id, kind::text AS kind, slug, version, canonical_lang,
                   status::text AS status, visibility::text AS visibility,
                   exposure::text AS exposure, app_ids, product_modules, domains,
                   label, summary, body, review, ip_clearance
            FROM csk_core.v_live
            WHERE channel = %s AND entity_id = %s
        """
        with self._pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            apply_db_security_context(cur, ctx)
            try:
                row = cur.execute(sql, (ctx.channel, entity_id)).fetchone()
                cols = [d.name for d in cur.description or ()]
            finally:
                cur.execute("RESET ROLE")
        if row is None:
            return None
        rec = dict(zip(cols, row, strict=True))
        return rec if include_unredacted_internal else redact_entity_for_exposure(rec)

    def get_translation(
        self, entity_id: str, version: str, field_name: str, lang: str
    ) -> str | None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            row = cur.execute(
                """
                SELECT text
                FROM csk_core.translations
                WHERE entity_id = %s AND version = %s AND field = %s AND lang = %s
                """,
                (entity_id, version, field_name, lang),
            ).fetchone()
            return str(row[0]) if row is not None else None

    def search_passages(
        self, ctx: ExposureContext, query: str, *, limit: int = 5
    ) -> list[dict[str, Any]]:
        sql = """
            WITH q AS (
              SELECT NULLIF(
                replace(plainto_tsquery('english', %(query)s)::text, '&', '|'), ''
              )::tsquery AS tsq
            )
            SELECT c.chunk_id, c.document_id, c.anchor_id, c.heading, c.content,
                   d.verification_level, d.frontmatter, ts_rank(c.fts, q.tsq) AS score
            FROM csk_core.chunks c
            JOIN csk_core.documents d
              ON d.document_id = c.document_id AND d.version = c.doc_version
            CROSS JOIN q
            WHERE q.tsq IS NOT NULL AND c.fts @@ q.tsq
              AND NOT EXISTS (
                SELECT 1 FROM csk_core.documents newer
                WHERE newer.document_id = d.document_id
                  AND string_to_array(newer.version, '.')::int[] > string_to_array(d.version, '.')::int[]
              )
              AND (%(channel)s <> 'production'
                   OR COALESCE(d.frontmatter->'approval'->>'mode', '') <> 'auto_dev')
            ORDER BY score DESC, c.chunk_id
            LIMIT %(limit)s
        """
        with self._pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            apply_db_security_context(cur, ctx)
            try:
                rows = cur.execute(
                    sql, {"query": query, "channel": ctx.channel, "limit": limit}
                ).fetchall()
            finally:
                cur.execute("RESET ROLE")
        return [
            _passage(
                {"chunk_id": r[0], "document_id": r[1], "anchor_id": r[2], "heading": r[3], "content": r[4]},
                {"verification_level": r[5], "frontmatter": r[6]},
                float(r[7]),
            )
            for r in rows
        ]

    def get_document(self, ctx: ExposureContext, document_id: str) -> dict[str, Any] | None:
        with self._pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            apply_db_security_context(cur, ctx)
            try:
                row = cur.execute(
                    """
                    SELECT document_id, version, verification_level, frontmatter
                    FROM csk_core.documents
                    WHERE document_id = %(id)s
                      AND (%(channel)s <> 'production'
                           OR COALESCE(frontmatter->'approval'->>'mode', '') <> 'auto_dev')
                    ORDER BY string_to_array(version, '.')::int[] DESC
                    LIMIT 1
                    """,
                    {"id": document_id, "channel": ctx.channel},
                ).fetchone()
                if row is None:
                    return None
                chunks = cur.execute(
                    """
                    SELECT anchor_id, heading, content FROM csk_core.chunks
                    WHERE document_id = %s AND doc_version = %s ORDER BY ordinal
                    """,
                    (row[0], row[1]),
                ).fetchall()
            finally:
                cur.execute("RESET ROLE")
        return _document_view(
            {"document_id": row[0], "version": row[1], "verification_level": row[2], "frontmatter": row[3]},
            [{"anchor_id": c[0], "heading": c[1], "content": c[2]} for c in chunks],
        )

    def get_claim(self, claim_id: str) -> dict[str, Any] | None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            row = cur.execute(
                """
                SELECT claim_id, chunk_id, claim_kind, canonical_lang, statement,
                       formal, locator, verification_level
                FROM csk_core.claims
                WHERE claim_id = %s
                """,
                (claim_id,),
            ).fetchone()
            if row is None:
                return None
            cols = [d.name for d in cur.description or ()]
            return dict(zip(cols, row, strict=True))

    def _translations_for_search(self, lang: str) -> dict[str, dict[str, str]] | None:
        """Translated fields of live entities for ``lang`` (cached: releases are immutable)."""
        if lang == "en":
            return None
        cached = self._tr_search_cache.get(lang)
        if cached is not None:
            return cached
        with self._pool.connection() as conn, conn.cursor() as cur:
            rows = cur.execute(
                """
                SELECT t.entity_id, t.field, t.text
                FROM csk_core.translations t
                JOIN csk_core.v_live v
                  ON v.entity_id = t.entity_id AND v.version = t.version
                WHERE v.channel = %s AND t.lang = %s
                """,
                (self._channel, lang),
            ).fetchall()
        out: dict[str, dict[str, str]] = {}
        for eid, fld, txt in rows:
            out.setdefault(str(eid), {})[str(fld)] = str(txt)
        self._tr_search_cache[lang] = out
        return out

    def search_entities(
        self,
        ctx: ExposureContext,
        query: str,
        *,
        kind: str | None = None,
        lang: str = "en",
        limit: int = 10,
    ) -> list[tuple[dict[str, Any], RetrievalHit]]:
        visible = self.list_entities(ctx, kind=kind)
        with self._pool.connection() as conn, conn.cursor() as cur:
            rels = cur.execute(
                "SELECT src_id, rel_type, dst_id FROM csk_core.relations"
            ).fetchall()
        relations = [{"src_id": r[0], "rel_type": r[1], "dst_id": r[2]} for r in rels]
        hits = hybrid_search_entities(
            query,
            visible,
            relations,
            translations_by_entity=self._translations_for_search(lang),
            kind=kind,
            limit=limit,
        )
        by_id = {str(e["entity_id"]): e for e in visible}
        return [(by_id[h.entity_id], h) for h in hits if h.entity_id in by_id]
