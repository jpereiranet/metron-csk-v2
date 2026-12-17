"""Atomic, immutable-version release publisher (design §6.2, §11.5, milestone M2)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from metron_csk.i18n.templates import canonical_json_sha256, text_sha256
from metron_csk.logic import extract_predicate_vars
from metron_csk.store.validator import ReleaseValidationError, validate_release_bundle


class ImmutabilityError(RuntimeError):
    """Raised when attempting to overwrite an existing immutable entity version."""


def _upsert_entity_identity(cur: psycopg.Cursor[Any], ent: Mapping[str, Any]) -> None:
    eid = str(ent["entity_id"])
    kind = str(ent["kind"])
    slug = str(ent["slug"])
    existing = cur.execute(
        "SELECT kind::text, slug FROM csk_core.entities WHERE entity_id = %s",
        (eid,),
    ).fetchone()
    if existing is not None:
        if str(existing[0]) != kind or str(existing[1]) != slug:
            raise ImmutabilityError(
                f"Entity '{eid}' identity mismatch: existing ({existing[0]}, {existing[1]}) "
                f"vs bundle ({kind}, {slug})"
            )
        return
    cur.execute(
        "INSERT INTO csk_core.entities (entity_id, kind, slug) VALUES (%s, %s::csk_core.entity_kind, %s)",
        (eid, kind, slug),
    )


def _insert_entity_version(cur: psycopg.Cursor[Any], ent: Mapping[str, Any]) -> bool:
    """Insert entity_version if absent; verify exact immutability if already present.

    Returns True if newly inserted, False if identical immutable version already existed.
    """
    eid = str(ent["entity_id"])
    ver = str(ent["version"])
    body = ent["body"]
    body_sha = canonical_json_sha256(body)
    existing = cur.execute(
        """
        SELECT canonical_lang, status::text, visibility::text, exposure::text,
               label, summary, body_sha256
        FROM csk_core.entity_versions
        WHERE entity_id = %s AND version = %s
        """,
        (eid, ver),
    ).fetchone()
    if existing is not None:
        expected = (
            str(ent["canonical_lang"]),
            str(ent["status"]),
            str(ent["visibility"]),
            str(ent["exposure"]),
            str(ent["label"]),
            str(ent["summary"]),
            body_sha,
        )
        if tuple(str(x) for x in existing) != expected:
            raise ImmutabilityError(
                f"Immutable entity version ({eid}, {ver}) already exists with different content"
            )
        return False

    cur.execute(
        """
        INSERT INTO csk_core.entity_versions (
          entity_id, version, canonical_lang, status, visibility, exposure,
          app_ids, product_modules, domains, label, summary, body, body_sha256,
          review, ip_clearance
        ) VALUES (
          %s, %s, %s, %s::csk_core.review_status, %s::csk_core.visibility, %s::csk_core.exposure,
          %s, %s, %s, %s, %s, %s, %s, %s, %s
        )
        """,
        (
            eid,
            ver,
            str(ent["canonical_lang"]),
            str(ent["status"]),
            str(ent["visibility"]),
            str(ent["exposure"]),
            list(ent["app_ids"]),
            list(ent["product_modules"]),
            list(ent["domains"]),
            str(ent["label"]),
            str(ent["summary"]),
            Jsonb(body),
            body_sha,
            Jsonb(ent["review"]),
            str(ent["ip_clearance"]),
        ),
    )
    return True


def _insert_documents_chunks_claims(
    cur: psycopg.Cursor[Any], bundle: Mapping[str, Any]
) -> None:
    for doc in bundle.get("documents", []):
        cur.execute(
            """
            INSERT INTO csk_core.documents (
              document_id, version, layer, doc_type, canonical_lang, status, visibility,
              product_modules, source_id, verification_level, frontmatter
            ) VALUES (
              %s, %s, %s, %s, %s, %s::csk_core.review_status, %s::csk_core.visibility,
              %s, %s, %s, %s
            )
            ON CONFLICT (document_id, version) DO NOTHING
            """,
            (
                str(doc["document_id"]),
                str(doc["version"]),
                str(doc["layer"]),
                str(doc["doc_type"]),
                str(doc["canonical_lang"]),
                str(doc["status"]),
                str(doc["visibility"]),
                list(doc.get("product_modules", [])),
                doc.get("source_id"),
                str(doc["verification_level"]),
                Jsonb(doc["frontmatter"]),
            ),
        )

    # Canonical chunks first so translation_of FKs resolve cleanly
    chunks = list(bundle.get("chunks", []))
    ordered_chunks = sorted(chunks, key=lambda c: 0 if c.get("translation_of") is None else 1)
    for ch in ordered_chunks:
        content = str(ch["content"])
        lang = str(ch["language"])
        fts_reg = "spanish" if lang.startswith("es") else "english"
        cur.execute(
            f"""
            INSERT INTO csk_core.chunks (
              chunk_id, document_id, doc_version, anchor_id, language,
              translation_of, translated_from_sha, heading, ordinal,
              content, content_sha256, printed_locator, fts
            ) VALUES (
              %s, %s, %s, %s, %s,
              %s, %s, %s, %s,
              %s, %s, %s, to_tsvector('{fts_reg}', csk_core.immutable_unaccent(%s))
            )
            ON CONFLICT (chunk_id) DO NOTHING
            """,
            (
                str(ch["chunk_id"]),
                str(ch["document_id"]),
                str(ch["doc_version"]),
                str(ch["anchor_id"]),
                lang,
                ch.get("translation_of"),
                ch.get("translated_from_sha"),
                ch.get("heading"),
                int(ch["ordinal"]),
                content,
                text_sha256(content),
                ch.get("printed_locator"),
                content,
            ),
        )

    for clm in bundle.get("claims", []):
        cur.execute(
            """
            INSERT INTO csk_core.claims (
              claim_id, chunk_id, claim_kind, canonical_lang, statement, formal,
              locator, verification_level
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (claim_id) DO NOTHING
            """,
            (
                str(clm["claim_id"]),
                clm.get("chunk_id"),
                str(clm["claim_kind"]),
                str(clm["canonical_lang"]),
                str(clm["statement"]),
                Jsonb(clm["formal"]) if clm.get("formal") is not None else None,
                str(clm["locator"]),
                str(clm["verification_level"]),
            ),
        )


def _insert_logic_rows(cur: psycopg.Cursor[Any], ent: Mapping[str, Any]) -> None:
    eid = str(ent["entity_id"])
    ver = str(ent["version"])
    kind = str(ent["kind"])
    body = ent["body"]

    if kind == "variable":
        cur.execute(
            """
            INSERT INTO csk_logic.state_vars (
              var_name, entity_id, value_type, enum_values, unit, min_value, max_value, scope, source
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (var_name) DO UPDATE SET
              entity_id = EXCLUDED.entity_id,
              value_type = EXCLUDED.value_type,
              enum_values = EXCLUDED.enum_values,
              unit = EXCLUDED.unit,
              min_value = EXCLUDED.min_value,
              max_value = EXCLUDED.max_value,
              scope = EXCLUDED.scope,
              source = EXCLUDED.source
            """,
            (
                str(body["var_name"]),
                eid,
                str(body["value_type"]),
                list(body["enum_values"]) if body.get("enum_values") else None,
                body.get("unit"),
                body.get("min_value"),
                body.get("max_value"),
                body.get("scope"),
                body.get("source"),
            ),
        )
    elif kind == "capability":
        cur.execute(
            """
            INSERT INTO csk_logic.capabilities (
              entity_id, version, app_id, tool_name, app_version_range,
              input_schema, output_schema, autonomy, idempotent, est_cost
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (entity_id, version) DO NOTHING
            """,
            (
                eid,
                ver,
                str(body["app_id"]),
                str(body["tool_name"]),
                str(body["app_version_range"]),
                Jsonb(body["input_schema"]),
                Jsonb(body["output_schema"]),
                str(body["autonomy"]),
                bool(body["idempotent"]),
                body.get("est_cost"),
            ),
        )
        for rw in body.get("reads_writes", []):
            cur.execute(
                """
                INSERT INTO csk_logic.cap_reads_writes (cap_entity, cap_version, var_name, mode)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (eid, ver, str(rw["var_name"]), str(rw["mode"])),
            )
        for out in body.get("outputs", []):
            cur.execute(
                """
                INSERT INTO csk_logic.cap_outputs (cap_entity, cap_version, json_path, var_name, metric_id)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (eid, ver, str(out["json_path"]), str(out["var_name"]), out.get("metric_id")),
            )
        for err in body.get("errors", []):
            cur.execute(
                """
                INSERT INTO csk_logic.cap_errors (cap_entity, cap_version, error_code, meaning, remedy)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (
                    eid,
                    ver,
                    str(err["error_code"]),
                    str(err["meaning"]),
                    Jsonb(err["remedy"]) if err.get("remedy") is not None else None,
                ),
            )
    elif kind == "rule":
        cur.execute(
            """
            INSERT INTO csk_logic.rules (
              entity_id, version, scope, predicate, on_true, on_false, on_unknown,
              severity, message_key, message_template, std_entity
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (entity_id, version) DO NOTHING
            """,
            (
                eid,
                ver,
                str(body["scope"]),
                Jsonb(body["predicate"]),
                str(body["on_true"]),
                str(body["on_false"]),
                str(body["on_unknown"]),
                str(body["severity"]),
                str(body["message_key"]),
                str(body["message_template"]),
                body.get("std_entity"),
            ),
        )
        for var_name in sorted(extract_predicate_vars(body["predicate"])):
            cur.execute(
                """
                INSERT INTO csk_logic.rule_vars (rule_entity, rule_version, var_name)
                VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (eid, ver, var_name),
            )
        for claim_id in body.get("grounds", []):
            cur.execute(
                """
                INSERT INTO csk_logic.rule_grounds (rule_entity, rule_version, claim_id)
                VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (eid, ver, str(claim_id)),
            )
    elif kind == "diagnostic":
        cur.execute(
            """
            INSERT INTO csk_logic.diagnostics (
              entity_id, version, symptoms, causes, discriminating_checks, remedies
            ) VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (entity_id, version) DO NOTHING
            """,
            (
                eid,
                ver,
                Jsonb(body["symptoms"]),
                Jsonb(body["causes"]),
                Jsonb(body["discriminating_checks"]),
                Jsonb(body["remedies"]),
            ),
        )
    elif kind == "goal":
        cur.execute(
            """
            INSERT INTO csk_logic.goals (
              entity_id, version, app_id, intent_keywords, example_requests,
              required_context, output_kinds
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (entity_id, version) DO NOTHING
            """,
            (
                eid,
                ver,
                str(body["app_id"]),
                list(body["intent_keywords"]),
                list(body["example_requests"]),
                Jsonb(body.get("required_context", {})),
                list(body["output_kinds"]),
            ),
        )
    elif kind == "method":
        cur.execute(
            """
            INSERT INTO csk_logic.methods (
              entity_id, version, goal_entity, applicability, exclusions, origin,
              min_autonomy, report_template, confidence
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (entity_id, version) DO NOTHING
            """,
            (
                eid,
                ver,
                str(body["goal_entity"]),
                Jsonb(body["applicability"]),
                Jsonb(body.get("exclusions", [])),
                str(body["origin"]),
                body.get("min_autonomy"),
                body.get("report_template"),
                Jsonb(body.get("confidence", {})),
            ),
        )
        for step in body["steps"]:
            cur.execute(
                """
                INSERT INTO csk_logic.method_steps (
                  method_entity, method_version, step_id, step_kind, intent,
                  capability_any_of, default_args, arg_bindings, guard, optional,
                  effects, acceptance, on_fail
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (method_entity, method_version, step_id) DO NOTHING
                """,
                (
                    eid,
                    ver,
                    str(step["step_id"]),
                    str(step["step_kind"]),
                    str(step["intent"]),
                    list(step.get("capability_any_of", [])),
                    Jsonb(step.get("default_args", {})),
                    Jsonb(step.get("arg_bindings", {})),
                    Jsonb(step["guard"]) if step.get("guard") is not None else None,
                    bool(step.get("optional", False)),
                    Jsonb(step.get("effects", [])),
                    Jsonb(step["acceptance"]) if step.get("acceptance") is not None else None,
                    Jsonb(step["on_fail"]) if step.get("on_fail") is not None else None,
                ),
            )
        for edge in body["edges"]:
            cur.execute(
                """
                INSERT INTO csk_logic.method_edges (
                  method_entity, method_version, src_step, dst_step, condition, edge_kind
                ) VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (
                    eid,
                    ver,
                    str(edge["src_step"]),
                    str(edge["dst_step"]),
                    Jsonb(edge["condition"]) if edge.get("condition") is not None else None,
                    str(edge["edge_kind"]),
                ),
            )


def _insert_i18n(cur: psycopg.Cursor[Any], bundle: Mapping[str, Any]) -> None:
    for tr in bundle.get("translations", []):
        text = str(tr["text"])
        lang = str(tr["lang"])
        fts_reg = "spanish" if lang.startswith("es") else "english"
        cur.execute(
            f"""
            INSERT INTO csk_core.translations (
              entity_id, version, field, lang, text, translated_from_sha,
              method, reviewer, reviewed_at, glossary_version, fts
            ) VALUES (
              %s, %s, %s, %s, %s, %s,
              %s, %s, %s, %s, to_tsvector('{fts_reg}', csk_core.immutable_unaccent(%s))
            )
            ON CONFLICT (entity_id, version, field, lang) DO UPDATE SET
              text = EXCLUDED.text,
              translated_from_sha = EXCLUDED.translated_from_sha,
              method = EXCLUDED.method,
              reviewer = EXCLUDED.reviewer,
              reviewed_at = EXCLUDED.reviewed_at,
              glossary_version = EXCLUDED.glossary_version,
              fts = EXCLUDED.fts
            """,
            (
                str(tr["entity_id"]),
                str(tr["version"]),
                str(tr["field"]),
                lang,
                text,
                str(tr["translated_from_sha"]),
                str(tr["method"]),
                tr.get("reviewer"),
                tr.get("reviewed_at"),
                str(tr["glossary_version"]),
                text,
            ),
        )

    for gl in bundle.get("glossary", []):
        cur.execute(
            """
            INSERT INTO csk_core.glossary (term_id, entity_id, lang, term, kind, definition)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (term_id, lang, term) DO UPDATE SET
              entity_id = EXCLUDED.entity_id,
              kind = EXCLUDED.kind,
              definition = EXCLUDED.definition
            """,
            (
                str(gl["term_id"]),
                gl.get("entity_id"),
                str(gl["lang"]),
                str(gl["term"]),
                str(gl["kind"]),
                gl.get("definition"),
            ),
        )

    for al in bundle.get("aliases", []):
        cur.execute(
            """
            INSERT INTO csk_core.aliases (entity_id, lang, alias)
            VALUES (%s, %s, %s)
            ON CONFLICT DO NOTHING
            """,
            (str(al["entity_id"]), str(al["lang"]), str(al["alias"])),
        )


def publish_release(
    conn: psycopg.Connection[Any],
    bundle: Mapping[str, Any],
    schemas_dir: Path | None = None,
    *,
    manifest: Mapping[str, Any] | None = None,
    contracts: Mapping[str, Mapping[str, Any]] | None = None,
) -> str:
    """Validate and atomically publish a release bundle, updating the channel pointer."""
    issues = validate_release_bundle(
        bundle, schemas_dir=schemas_dir, manifest=manifest, contracts=contracts
    )
    if issues:
        raise ReleaseValidationError(issues)

    release_id = str(bundle["release_id"])
    channel = str(bundle["channel"])
    entities = list(bundle["entities"])
    # Insert variables first so foreign keys in csk_logic.* resolve cleanly.
    ordered_entities = sorted(entities, key=lambda e: 0 if e["kind"] == "variable" else 1)

    with conn.transaction(), conn.cursor() as cur:
        for ent in ordered_entities:
            _upsert_entity_identity(cur, ent)
            _insert_entity_version(cur, ent)

        _insert_documents_chunks_claims(cur, bundle)

        for ent in ordered_entities:
            _insert_logic_rows(cur, ent)

        _insert_i18n(cur, bundle)

        cur.execute(
            """
            INSERT INTO csk_core.releases (
              release_id, channel, git_sha, manifest_sha256, capability_digest, published_at
            ) VALUES (
              %s, %s, %s, %s, %s, CASE WHEN %s = 'production' THEN now() ELSE NULL END
            )
            """,
            (
                release_id,
                channel,
                bundle.get("git_sha"),
                canonical_json_sha256(bundle),
                bundle.get("capability_digest"),
                channel,
            ),
        )

        for ent in ordered_entities:
            cur.execute(
                """
                INSERT INTO csk_core.release_members (release_id, entity_id, version)
                VALUES (%s, %s, %s)
                """,
                (release_id, str(ent["entity_id"]), str(ent["version"])),
            )

        for rel in bundle.get("relations", []):
            cur.execute(
                """
                INSERT INTO csk_core.relations (release_id, src_id, rel_type, dst_id, attrs)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    release_id,
                    str(rel["src_id"]),
                    str(rel["rel_type"]),
                    str(rel["dst_id"]),
                    Jsonb(rel.get("attrs", {})),
                ),
            )

        cur.execute(
            """
            INSERT INTO csk_core.channel_pointers (channel, release_id, updated_at)
            VALUES (%s, %s, now())
            ON CONFLICT (channel) DO UPDATE SET
              release_id = EXCLUDED.release_id,
              updated_at = now()
            """,
            (channel, release_id),
        )

    return release_id
