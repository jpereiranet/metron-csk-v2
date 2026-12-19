"""Release bundle schema, logic, referential, and i18n validator (milestone M2)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jsonschema
from referencing import Registry, Resource

from metron_csk.capabilities.coverage import check_manifest_coverage
from metron_csk.i18n.templates import (
    extract_placeholders,
    text_sha256,
    validate_translation_placeholders,
)
from metron_csk.logic import (
    OnUnknownPolicy,
    RuleScope,
    RuleSpec,
    Severity,
    StateVar,
    StateVocabulary,
    ValueType,
    VarScope,
    VarSource,
    validate_effect_against_vocabulary,
    validate_predicate_against_vocabulary,
)
from metron_csk.logic.deliberation import validate_deliberation

DEFAULT_SCHEMAS_DIR = Path(__file__).resolve().parents[3] / "schemas"
LIVE_PRODUCTION_STATUSES = frozenset({"reviewed", "published"})


@dataclass(frozen=True, slots=True)
class ReleaseIssue:
    """Blocking validation error discovered before publishing a release."""

    path: str
    code: str
    message: str


class ReleaseValidationError(ValueError):
    """Raised when a release bundle fails validation and cannot be published."""

    def __init__(self, issues: list[ReleaseIssue]) -> None:
        self.issues = issues
        summary = "; ".join(f"[{i.code}] {i.path}: {i.message}" for i in issues[:5])
        if len(issues) > 5:
            summary += f" (+{len(issues) - 5} more)"
        super().__init__(f"Release validation failed ({len(issues)} issue(s)): {summary}")


def _build_schema_validator(schemas_dir: Path) -> jsonschema.Draft202012Validator:
    entity_schema = json.loads((schemas_dir / "entity.schema.json").read_text(encoding="utf-8"))
    release_schema = json.loads((schemas_dir / "release.schema.json").read_text(encoding="utf-8"))
    predicate_schema = json.loads((schemas_dir / "predicate.schema.json").read_text(encoding="utf-8"))

    resources = [
        (entity_schema["$id"], Resource.from_contents(entity_schema)),
        ("https://metron-csk.local/schemas/entity.schema.json", Resource.from_contents(entity_schema)),
        ("entity.schema.json", Resource.from_contents(entity_schema)),
        (release_schema["$id"], Resource.from_contents(release_schema)),
        (predicate_schema["$id"], Resource.from_contents(predicate_schema)),
    ]
    registry: Registry[Any] = Registry().with_resources(resources)
    return jsonschema.Draft202012Validator(release_schema, registry=registry)


def _entity_translatable_fields(entity: Mapping[str, Any]) -> dict[str, str]:
    fields: dict[str, str] = {
        "label": str(entity["label"]),
        "summary": str(entity["summary"]),
    }
    body = entity.get("body", {})
    if entity["kind"] == "rule" and isinstance(body.get("message_template"), str):
        fields["message_template"] = body["message_template"]
    i18n_fields = body.get("i18n_fields")
    if isinstance(i18n_fields, Mapping):
        for k, v in i18n_fields.items():
            if isinstance(k, str) and isinstance(v, str):
                fields[k] = v
    return fields


def _user_required_fields(entity: Mapping[str, Any]) -> tuple[str, ...]:
    kind = entity["kind"]
    body = entity.get("body", {})
    if kind == "rule":
        return ("message_template",)
    if kind == "report_template":
        i18n_fields = body.get("i18n_fields", {})
        return tuple(sorted(k for k in i18n_fields if isinstance(k, str)))
    if kind == "diagnostic" and isinstance(body.get("i18n_fields"), Mapping):
        return tuple(sorted(k for k in body["i18n_fields"] if isinstance(k, str)))
    return ()


def validate_release_bundle(
    bundle: Mapping[str, Any],
    schemas_dir: Path | None = None,
    *,
    manifest: Mapping[str, Any] | None = None,
    contracts: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[ReleaseIssue]:
    """Validate schemas, closed vocabulary, logic rules, references, and translations.

    ``contracts`` maps an ``app_id`` to the tool contract of that application. The decision points
    of an application that has one are checked against it.
    """
    s_dir = schemas_dir or DEFAULT_SCHEMAS_DIR
    validator = _build_schema_validator(s_dir)
    issues: list[ReleaseIssue] = []

    for err in sorted(validator.iter_errors(bundle), key=lambda e: list(e.path)):
        loc = "$." + ".".join(str(p) for p in err.path) if err.path else "$"
        issues.append(ReleaseIssue(path=loc, code="schema_error", message=err.message))
    if issues:
        return issues

    channel = str(bundle["channel"])
    entities: list[Mapping[str, Any]] = list(bundle["entities"])
    relations: list[Mapping[str, Any]] = list(bundle.get("relations", []))
    documents: list[Mapping[str, Any]] = list(bundle.get("documents", []))
    chunks: list[Mapping[str, Any]] = list(bundle.get("chunks", []))
    claims: list[Mapping[str, Any]] = list(bundle.get("claims", []))
    translations: list[Mapping[str, Any]] = list(bundle.get("translations", []))

    entity_by_id: dict[str, Mapping[str, Any]] = {}
    slug_to_id: dict[str, str] = {}
    state_vars_list: list[StateVar] = []

    for idx, ent in enumerate(entities):
        eid = str(ent["entity_id"])
        slug = str(ent["slug"])
        if eid in entity_by_id:
            issues.append(
                ReleaseIssue(
                    path=f"$.entities[{idx}].entity_id",
                    code="duplicate_entity",
                    message=f"Duplicate entity_id '{eid}' in release",
                )
            )
            continue
        if slug in slug_to_id and slug_to_id[slug] != eid:
            issues.append(
                ReleaseIssue(
                    path=f"$.entities[{idx}].slug",
                    code="duplicate_slug",
                    message=f"Slug '{slug}' already claimed by '{slug_to_id[slug]}'",
                )
            )
        entity_by_id[eid] = ent
        slug_to_id[slug] = eid

        if channel == "production":
            if ent["canonical_lang"] != "en":
                issues.append(
                    ReleaseIssue(
                        path=f"$.entities[{idx}].canonical_lang",
                        code="non_canonical_lang",
                        message=f"Production entity '{eid}' must have canonical_lang='en'",
                    )
                )
            if ent["status"] not in LIVE_PRODUCTION_STATUSES:
                issues.append(
                    ReleaseIssue(
                        path=f"$.entities[{idx}].status",
                        code="unreviewed_status",
                        message=(
                            f"Production entity '{eid}' has status '{ent['status']}'; "
                            "must be 'reviewed' or 'published'"
                        ),
                    )
                )

        if ent["kind"] == "variable":
            body = ent["body"]
            try:
                sv = StateVar(
                    var_name=str(body["var_name"]),
                    value_type=ValueType(body["value_type"]),
                    enum_values=tuple(body.get("enum_values") or ()),
                    unit=body.get("unit"),
                    min_value=body.get("min_value"),
                    max_value=body.get("max_value"),
                    scope=VarScope(body["scope"]) if body.get("scope") else None,
                    source=VarSource(body["source"]) if body.get("source") else None,
                    entity_id=eid,
                )
                state_vars_list.append(sv)
            except ValueError as exc:
                issues.append(
                    ReleaseIssue(
                        path=f"$.entities[{idx}].body",
                        code="invalid_state_var",
                        message=str(exc),
                    )
                )

    try:
        vocab = StateVocabulary(state_vars_list)
    except ValueError as exc:
        issues.append(ReleaseIssue(path="$.entities", code="duplicate_state_var", message=str(exc)))
        return issues

    # Index documents, chunks, claims
    doc_keys: set[tuple[str, str]] = set()
    for idx, doc in enumerate(documents):
        dk = (str(doc["document_id"]), str(doc["version"]))
        if dk in doc_keys:
            issues.append(
                ReleaseIssue(
                    path=f"$.documents[{idx}]",
                    code="duplicate_document",
                    message=f"Duplicate document {dk}",
                )
            )
        doc_keys.add(dk)
        if channel == "production":
            if doc["canonical_lang"] != "en":
                issues.append(
                    ReleaseIssue(
                        path=f"$.documents[{idx}].canonical_lang",
                        code="non_canonical_lang",
                        message=f"Production document '{dk[0]}' must have canonical_lang='en'",
                    )
                )
            if doc["status"] not in LIVE_PRODUCTION_STATUSES:
                issues.append(
                    ReleaseIssue(
                        path=f"$.documents[{idx}].status",
                        code="unreviewed_status",
                        message=f"Production document '{dk[0]}' status '{doc['status']}' blocked",
                    )
                )

    chunk_by_id: dict[str, Mapping[str, Any]] = {}
    for idx, ch in enumerate(chunks):
        cid = str(ch["chunk_id"])
        chunk_by_id[cid] = ch
        dk = (str(ch["document_id"]), str(ch["doc_version"]))
        if dk not in doc_keys:
            issues.append(
                ReleaseIssue(
                    path=f"$.chunks[{idx}]",
                    code="dangling_reference",
                    message=f"Chunk '{cid}' references unknown document {dk}",
                )
            )

    for idx, ch in enumerate(chunks):
        t_of = ch.get("translation_of")
        if t_of is not None:
            src_chunk = chunk_by_id.get(str(t_of))
            if src_chunk is None:
                issues.append(
                    ReleaseIssue(
                        path=f"$.chunks[{idx}].translation_of",
                        code="dangling_reference",
                        message=f"Chunk '{ch['chunk_id']}' references unknown translation_of '{t_of}'",
                    )
                )
            elif ch.get("translated_from_sha") != text_sha256(str(src_chunk["content"])):
                issues.append(
                    ReleaseIssue(
                        path=f"$.chunks[{idx}].translated_from_sha",
                        code="stale_translation",
                        message=f"Translated chunk '{ch['chunk_id']}' hash does not match source chunk",
                    )
                )

    claim_by_id: dict[str, Mapping[str, Any]] = {}
    for idx, clm in enumerate(claims):
        clm_id = str(clm["claim_id"])
        claim_by_id[clm_id] = clm
        c_ref = clm.get("chunk_id")
        if c_ref is not None and str(c_ref) not in chunk_by_id:
            issues.append(
                ReleaseIssue(
                    path=f"$.claims[{idx}].chunk_id",
                    code="dangling_reference",
                    message=f"Claim '{clm_id}' references unknown chunk '{c_ref}'",
                )
            )

    # Validate capabilities, rules, methods
    for idx, ent in enumerate(entities):
        eid = str(ent["entity_id"])
        kind = ent["kind"]
        body = ent["body"]

        if kind == "capability":
            for rw_i, rw in enumerate(body.get("reads_writes", [])):
                if rw["var_name"] not in vocab:
                    issues.append(
                        ReleaseIssue(
                            path=f"$.entities[{idx}].body.reads_writes[{rw_i}].var_name",
                            code="unknown_variable",
                            message=f"Unknown state variable '{rw['var_name']}'",
                        )
                    )
            for out_i, out in enumerate(body.get("outputs", [])):
                if out["var_name"] not in vocab:
                    issues.append(
                        ReleaseIssue(
                            path=f"$.entities[{idx}].body.outputs[{out_i}].var_name",
                            code="unknown_variable",
                            message=f"Unknown state variable '{out['var_name']}'",
                        )
                    )
                mid = out.get("metric_id")
                if mid is not None and (mid not in entity_by_id or entity_by_id[mid]["kind"] != "metric"):
                    issues.append(
                        ReleaseIssue(
                            path=f"$.entities[{idx}].body.outputs[{out_i}].metric_id",
                            code="dangling_reference",
                            message=f"Capability '{eid}' references unknown metric '{mid}'",
                        )
                    )

        elif kind == "diagnostic" and "deliberation" in body:
            apps = [a for a in (ent.get("app_ids") or ()) if contracts and a in contracts] or [None]
            seen: set[tuple[str, str, str]] = set()
            for app in apps:
                for d_err in validate_deliberation(
                    body["deliberation"],
                    vocab,
                    path=f"$.entities[{idx}].body.deliberation",
                    contract=contracts[app] if app is not None and contracts else None,
                ):
                    key = (d_err.path, d_err.code, d_err.message)
                    if key not in seen:
                        seen.add(key)
                        issues.append(ReleaseIssue(path=d_err.path, code=d_err.code, message=d_err.message))

        elif kind == "rule":
            try:
                RuleSpec(
                    entity_id=eid,
                    version=str(ent["version"]),
                    scope=RuleScope(body["scope"]),
                    predicate=body["predicate"],
                    on_true=str(body["on_true"]),
                    on_false=str(body["on_false"]),
                    on_unknown=OnUnknownPolicy(body["on_unknown"]),
                    severity=Severity(body["severity"]),
                    std_entity=body.get("std_entity"),
                )
            except ValueError as exc:
                issues.append(
                    ReleaseIssue(
                        path=f"$.entities[{idx}].body",
                        code="fail_closed_violation",
                        message=str(exc),
                    )
                )

            try:
                extract_placeholders(str(body["message_template"]))
            except ValueError as exc:
                issues.append(
                    ReleaseIssue(
                        path=f"$.entities[{idx}].body.message_template",
                        code="invalid_template",
                        message=str(exc),
                    )
                )

            for p_err in validate_predicate_against_vocabulary(
                body["predicate"], vocab, path=f"$.entities[{idx}].body.predicate"
            ):
                issues.append(
                    ReleaseIssue(path=p_err.path, code=p_err.code, message=p_err.message)
                )

            std_id = body.get("std_entity")
            if std_id is not None and (
                std_id not in entity_by_id or entity_by_id[std_id]["kind"] != "standard"
            ):
                issues.append(
                    ReleaseIssue(
                        path=f"$.entities[{idx}].body.std_entity",
                        code="dangling_reference",
                        message=f"Rule '{eid}' references unknown standard '{std_id}'",
                    )
                )

            grounds = list(body.get("grounds", []))
            require_verified = (channel == "production") or (ent["status"] in LIVE_PRODUCTION_STATUSES)
            # A declared laboratory criterion is evidence too, but never for safety or compliance (ADR 0019).
            declared = bool(body.get("declared_criterion")) and body["scope"] not in ("safety", "compliance")
            if require_verified and not grounds and not declared:
                issues.append(
                    ReleaseIssue(
                        path=f"$.entities[{idx}].body.grounds",
                        code="missing_grounding",
                        message=f"Reviewed/production rule '{eid}' must link to at least one verified claim",
                    )
                )
            for g_i, clm_id in enumerate(grounds):
                clm_row = claim_by_id.get(str(clm_id))
                if clm_row is None:
                    issues.append(
                        ReleaseIssue(
                            path=f"$.entities[{idx}].body.grounds[{g_i}]",
                            code="dangling_reference",
                            message=f"Rule '{eid}' references unknown claim '{clm_id}'",
                        )
                    )
                elif require_verified and clm_row["verification_level"] != "verified":
                    issues.append(
                        ReleaseIssue(
                            path=f"$.entities[{idx}].body.grounds[{g_i}]",
                            code="unverified_claim",
                            message=(
                                f"Rule '{eid}' references claim '{clm_id}' with "
                                f"verification_level='{clm_row['verification_level']}'"
                            ),
                        )
                    )

        elif kind == "method":
            goal_id = str(body["goal_entity"])
            if goal_id not in entity_by_id or entity_by_id[goal_id]["kind"] != "goal":
                issues.append(
                    ReleaseIssue(
                        path=f"$.entities[{idx}].body.goal_entity",
                        code="dangling_reference",
                        message=f"Method '{eid}' references unknown goal '{goal_id}'",
                    )
                )
            rpt_id = body.get("report_template")
            if rpt_id is not None and (
                rpt_id not in entity_by_id or entity_by_id[rpt_id]["kind"] != "report_template"
            ):
                issues.append(
                    ReleaseIssue(
                        path=f"$.entities[{idx}].body.report_template",
                        code="dangling_reference",
                        message=f"Method '{eid}' references unknown report_template '{rpt_id}'",
                    )
                )
            # An empty applicability means the method always applies.
            if body["applicability"]:
                for p_err in validate_predicate_against_vocabulary(
                    body["applicability"], vocab, path=f"$.entities[{idx}].body.applicability"
                ):
                    issues.append(ReleaseIssue(path=p_err.path, code=p_err.code, message=p_err.message))

            step_ids: set[str] = set()
            for s_i, step in enumerate(body["steps"]):
                sid = str(step["step_id"])
                if sid in step_ids:
                    issues.append(
                        ReleaseIssue(
                            path=f"$.entities[{idx}].body.steps[{s_i}].step_id",
                            code="duplicate_step",
                            message=f"Duplicate step_id '{sid}' in method '{eid}'",
                        )
                    )
                step_ids.add(sid)
                for c_i, cap_id in enumerate(step.get("capability_any_of", [])):
                    if cap_id not in entity_by_id or entity_by_id[cap_id]["kind"] != "capability":
                        issues.append(
                            ReleaseIssue(
                                path=f"$.entities[{idx}].body.steps[{s_i}].capability_any_of[{c_i}]",
                                code="dangling_reference",
                                message=(
                                    f"Method '{eid}' step '{sid}' references unknown "
                                    f"capability '{cap_id}'"
                                ),
                            )
                        )
                if step.get("guard") is not None:
                    for p_err in validate_predicate_against_vocabulary(
                        step["guard"], vocab, path=f"$.entities[{idx}].body.steps[{s_i}].guard"
                    ):
                        issues.append(ReleaseIssue(path=p_err.path, code=p_err.code, message=p_err.message))
                if step.get("acceptance") is not None:
                    for p_err in validate_predicate_against_vocabulary(
                        step["acceptance"], vocab, path=f"$.entities[{idx}].body.steps[{s_i}].acceptance"
                    ):
                        issues.append(ReleaseIssue(path=p_err.path, code=p_err.code, message=p_err.message))
                for e_i, eff in enumerate(step.get("effects", [])):
                    for e_err in validate_effect_against_vocabulary(
                        eff, vocab, path=f"$.entities[{idx}].body.steps[{s_i}].effects[{e_i}]"
                    ):
                        issues.append(ReleaseIssue(path=e_err.path, code=e_err.code, message=e_err.message))

            for ed_i, edge in enumerate(body["edges"]):
                if str(edge["src_step"]) not in step_ids:
                    issues.append(
                        ReleaseIssue(
                            path=f"$.entities[{idx}].body.edges[{ed_i}].src_step",
                            code="dangling_step",
                            message=f"Unknown src_step '{edge['src_step']}' in method '{eid}'",
                        )
                    )
                if str(edge["dst_step"]) not in step_ids:
                    issues.append(
                        ReleaseIssue(
                            path=f"$.entities[{idx}].body.edges[{ed_i}].dst_step",
                            code="dangling_step",
                            message=f"Unknown dst_step '{edge['dst_step']}' in method '{eid}'",
                        )
                    )
                if edge.get("condition") is not None:
                    for p_err in validate_predicate_against_vocabulary(
                        edge["condition"], vocab, path=f"$.entities[{idx}].body.edges[{ed_i}].condition"
                    ):
                        issues.append(ReleaseIssue(path=p_err.path, code=p_err.code, message=p_err.message))

    # Validate relations
    for idx, rel in enumerate(relations):
        if rel["src_id"] not in entity_by_id:
            issues.append(
                ReleaseIssue(
                    path=f"$.relations[{idx}].src_id",
                    code="dangling_reference",
                    message=f"Relation src_id '{rel['src_id']}' not in release",
                )
            )
        if rel["dst_id"] not in entity_by_id:
            issues.append(
                ReleaseIssue(
                    path=f"$.relations[{idx}].dst_id",
                    code="dangling_reference",
                    message=f"Relation dst_id '{rel['dst_id']}' not in release",
                )
            )

    # Validate translations (staleness + placeholder parity + production user-facing coverage)
    trans_index: dict[tuple[str, str, str, str], Mapping[str, Any]] = {}
    for idx, tr in enumerate(translations):
        eid = str(tr["entity_id"])
        ver = str(tr["version"])
        field = str(tr["field"])
        lang = str(tr["lang"])
        tr_target = entity_by_id.get(eid)
        if tr_target is None or str(tr_target["version"]) != ver:
            issues.append(
                ReleaseIssue(
                    path=f"$.translations[{idx}]",
                    code="dangling_reference",
                    message=f"Translation targets missing entity version ({eid}, {ver})",
                )
            )
            continue

        src_fields = _entity_translatable_fields(tr_target)
        if field not in src_fields:
            issues.append(
                ReleaseIssue(
                    path=f"$.translations[{idx}].field",
                    code="unknown_translation_field",
                    message=f"Entity '{eid}' has no translatable field '{field}'",
                )
            )
            continue

        src_text = src_fields[field]
        expected_sha = text_sha256(src_text)
        if tr["translated_from_sha"] != expected_sha:
            issues.append(
                ReleaseIssue(
                    path=f"$.translations[{idx}].translated_from_sha",
                    code="stale_translation",
                    message=(
                        f"Translation ({eid}, {ver}, {field}, {lang}) is stale "
                        f"(expected sha {expected_sha})"
                    ),
                )
            )

        for ph_err in validate_translation_placeholders(src_text, str(tr["text"])):
            issues.append(
                ReleaseIssue(
                    path=f"$.translations[{idx}].text",
                    code="placeholder_mismatch",
                    message=ph_err,
                )
            )

        trans_index[(eid, ver, field, lang)] = tr

    if channel == "production":
        req_langs = list(bundle.get("required_user_langs", ["es"]))
        for idx, ent in enumerate(entities):
            eid = str(ent["entity_id"])
            ver = str(ent["version"])
            for field in _user_required_fields(ent):
                for lang in req_langs:
                    if lang == "en":
                        continue
                    tr_row = trans_index.get((eid, ver, field, lang))
                    if tr_row is None:
                        issues.append(
                            ReleaseIssue(
                                path=f"$.entities[{idx}]",
                                code="missing_user_translation",
                                message=(
                                    f"Production entity '{eid}' missing '{lang}' translation "
                                    f"for user-facing field '{field}'"
                                ),
                            )
                        )
                    elif tr_row["method"] != "human":
                        issues.append(
                            ReleaseIssue(
                                path=f"$.entities[{idx}]",
                                code="unreviewed_user_translation",
                                message=(
                                    f"Production user-facing field '{eid}.{field}' ({lang}) "
                                    f"requires method='human', got '{tr_row['method']}'"
                                ),
                            )
                        )

    if manifest is not None:
        cov = check_manifest_coverage(manifest, entities)
        if cov.missing_in_csk:
            issues.append(
                ReleaseIssue(
                    path="$.entities",
                    code="manifest_coverage_missing",
                    message=f"Manifest tools missing CAP entities: {list(cov.missing_in_csk)}",
                )
            )
        if cov.extra_in_csk:
            issues.append(
                ReleaseIssue(
                    path="$.entities",
                    code="manifest_coverage_extra",
                    message=f"CAP entities absent from manifest: {list(cov.extra_in_csk)}",
                )
            )
        for mis in cov.signature_mismatches:
            issues.append(
                ReleaseIssue(
                    path="$.entities",
                    code="manifest_signature_drift",
                    message=(
                        f"CAP '{mis.entity_id}' ({mis.tool_name}) diverged from manifest "
                        f"on {list(mis.differing_fields)}"
                    ),
                )
            )

    return issues
