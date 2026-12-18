"""MCP capability manifest validation, digest computation, and CAP-* ingestion (M3)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import jsonschema

from metron_csk.capabilities.versioning import parse_semver
from metron_csk.i18n.templates import canonical_json_sha256
from metron_csk.logic import StateVocabulary

DEFAULT_MANIFEST_SCHEMA_PATH = (
    Path(__file__).resolve().parents[3] / "schemas" / "capability-manifest.schema.json"
)


def _canonical_tool_signature(tool: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "tool_name": str(tool["tool_name"]),
        "read_only": bool(tool["read_only"]),
        "autonomy": str(tool["autonomy"]),
        "idempotent": bool(tool["idempotent"]),
        "input_schema": tool["input_schema"],
        "output_schema": tool["output_schema"],
        "reads_writes": sorted(
            (dict(rw) for rw in tool.get("reads_writes", [])),
            key=lambda x: (str(x["var_name"]), str(x["mode"])),
        ),
        "outputs": sorted(
            (dict(out) for out in tool.get("outputs", [])),
            key=lambda x: str(x["json_path"]),
        ),
        "errors": sorted(
            (dict(err) for err in tool.get("errors", [])),
            key=lambda x: str(x["error_code"]),
        ),
    }


def compute_capability_digest(tools: Sequence[Mapping[str, Any]]) -> str:
    """Compute deterministic sha256:<hex> digest over sorted canonical tool contracts."""
    normalized = sorted(
        (_canonical_tool_signature(t) for t in tools),
        key=lambda t: str(t["tool_name"]),
    )
    return f"sha256:{canonical_json_sha256(normalized)}"


def build_manifest_from_descriptors(
    *,
    app_id: str,
    app_version: str,
    descriptors: Sequence[Mapping[str, Any]],
    annotations: Mapping[str, Mapping[str, Any]] | None = None,
    default_output_schema: Mapping[str, Any] | None = None,
    ui_catalog: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a schema-valid capability manifest from MCP list_tools() descriptors."""
    ann_map = annotations or {}
    fallback_output = dict(default_output_schema or {"type": "object"})
    tools: list[dict[str, Any]] = []

    for desc in sorted(descriptors, key=lambda d: str(d.get("name", d.get("tool_name", "")))):
        name = str(desc.get("name") or desc["tool_name"])
        ann = dict(ann_map.get(name, {}))
        mcp_hints = desc.get("annotations", {}) if isinstance(desc.get("annotations"), Mapping) else {}
        read_only = bool(desc.get("read_only", mcp_hints.get("readOnlyHint", False)))
        autonomy = str(ann.get("autonomy") or ("read_only" if read_only else "reversible"))
        idempotent = bool(
            ann.get("idempotent", mcp_hints.get("idempotentHint", read_only))
        )
        tool_entry: dict[str, Any] = {
            "tool_name": name,
            "description": str(ann.get("description") or desc["description"]),
            "stage": str(ann.get("stage") or desc.get("stage") or "general"),
            "read_only": read_only,
            "autonomy": autonomy,
            "idempotent": idempotent,
            "input_schema": dict(desc.get("inputSchema") or desc["input_schema"]),
            "output_schema": dict(ann.get("output_schema") or fallback_output),
            "reads_writes": list(ann.get("reads_writes", [])),
            "outputs": list(ann.get("outputs", [])),
            "errors": list(ann.get("errors", [])),
        }
        if "tags" in ann or "tags" in desc:
            tool_entry["tags"] = list(ann.get("tags") or desc.get("tags", []))
        if "app_version_range" in ann:
            tool_entry["app_version_range"] = str(ann["app_version_range"])
        if "product_modules" in ann:
            tool_entry["product_modules"] = list(ann["product_modules"])
        if "operation_ids" in ann or "operation_ids" in desc:
            tool_entry["operation_ids"] = sorted(
                ann.get("operation_ids") or desc.get("operation_ids", [])
            )
        if "ui_element_ids" in ann or "ui_element_ids" in desc:
            tool_entry["ui_element_ids"] = list(
                ann.get("ui_element_ids") or desc.get("ui_element_ids", [])
            )
        tools.append(tool_entry)

    result: dict[str, Any] = {
        "schema_version": "1.0",
        "app_id": app_id,
        "app_version": app_version,
        "capability_digest": compute_capability_digest(tools),
        "tools": tools,
    }
    if ui_catalog is not None:
        result["ui_catalog"] = dict(ui_catalog)
    return result


def validate_manifest(
    manifest: Mapping[str, Any],
    vocab: StateVocabulary | None = None,
    schema_path: Path | None = None,
) -> list[str]:
    """Validate capability manifest against schema, digest, uniqueness, and state_vars."""
    s_path = schema_path or DEFAULT_MANIFEST_SCHEMA_PATH
    schema = json.loads(s_path.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    errors = [
        f"$.{'.'.join(str(p) for p in err.path)}: {err.message}" if err.path else f"$: {err.message}"
        for err in sorted(validator.iter_errors(manifest), key=lambda e: list(e.path))
    ]
    if errors:
        return errors

    expected_digest = compute_capability_digest(manifest["tools"])
    if manifest["capability_digest"] != expected_digest:
        errors.append(
            f"capability_digest mismatch: manifest has {manifest['capability_digest']}, "
            f"expected {expected_digest}"
        )

    seen_tools: set[str] = set()
    owner_of_operation: dict[str, str] = {}
    for idx, tool in enumerate(manifest["tools"]):
        tname = str(tool["tool_name"])
        if tname in seen_tools:
            errors.append(f"$.tools[{idx}].tool_name: duplicate tool '{tname}'")
        seen_tools.add(tname)
        for op in tool.get("operation_ids", []):
            if owner_of_operation.setdefault(str(op), tname) != tname:
                errors.append(
                    f"$.tools[{idx}].operation_ids: '{op}' already belongs to "
                    f"'{owner_of_operation[str(op)]}'"
                )

        if vocab is not None:
            for rw_i, rw in enumerate(tool["reads_writes"]):
                if rw["var_name"] not in vocab:
                    errors.append(
                        f"$.tools[{idx}].reads_writes[{rw_i}].var_name: "
                        f"unknown state_var '{rw['var_name']}'"
                    )
            for out_i, out in enumerate(tool["outputs"]):
                if out["var_name"] not in vocab:
                    errors.append(
                        f"$.tools[{idx}].outputs[{out_i}].var_name: "
                        f"unknown state_var '{out['var_name']}'"
                    )

    ui_catalog = manifest.get("ui_catalog")
    if isinstance(ui_catalog, Mapping):
        default_lang = str(ui_catalog.get("default_lang", "en"))
        extra_langs = [
            str(lang) for lang in ui_catalog.get("supported_langs", []) if str(lang) != default_lang
        ]
        seen_ui_ids: set[str] = set()
        for elem_i, elem in enumerate(ui_catalog.get("elements", [])):
            uid = str(elem["ui_id"])
            if uid in seen_ui_ids:
                errors.append(f"$.ui_catalog.elements[{elem_i}].ui_id: duplicate ui_id '{uid}'")
            seen_ui_ids.add(uid)
            translations = elem.get("translations", {})
            for lang in extra_langs:
                val = translations.get(lang)
                if not isinstance(val, str) or not val.strip():
                    errors.append(
                        f"$.ui_catalog.elements[{elem_i}].translations.{lang}: "
                        f"missing translation for '{uid}'"
                    )
            for tname in elem.get("mcp_tools", []):
                if str(tname) not in seen_tools:
                    errors.append(
                        f"$.ui_catalog.elements[{elem_i}].mcp_tools: unknown tool '{tname}'"
                    )
        for idx, tool in enumerate(manifest["tools"]):
            for uid in tool.get("ui_element_ids", []):
                if str(uid) not in seen_ui_ids:
                    errors.append(
                        f"$.tools[{idx}].ui_element_ids: unknown ui_id '{uid}'"
                    )

    return errors


def _default_version_range(app_version: str) -> str:
    sv = parse_semver(app_version)
    if sv.major == 0:
        return f">={sv.major}.{sv.minor}.{sv.patch} <0.{sv.minor + 1}.0"
    return f">={sv.major}.{sv.minor}.{sv.patch} <{sv.major + 1}.0.0"


def ingest_manifest(
    manifest: Mapping[str, Any],
    vocab: StateVocabulary,
    *,
    cap_id_map: Mapping[str, str] | None = None,
    version: str = "1.0.0",
    status: str = "reviewed",
    default_app_version_range: str | None = None,
) -> list[dict[str, Any]]:
    """Convert a validated capability manifest into canonical CAP-* entity dicts."""
    errs = validate_manifest(manifest, vocab=vocab)
    if errs:
        raise ValueError("Invalid capability manifest: " + "; ".join(errs))

    app_id = str(manifest["app_id"])
    app_version = str(manifest["app_version"])
    fallback_range = default_app_version_range or _default_version_range(app_version)
    id_map = dict(cap_id_map or {})

    used_nums: set[int] = set()
    for eid in id_map.values():
        if eid.startswith("CAP-") and eid[4:].isdigit():
            used_nums.add(int(eid[4:]))
    next_num = 1

    def _alloc_id(tname: str) -> str:
        nonlocal next_num
        if tname in id_map:
            return id_map[tname]
        while next_num in used_nums:
            next_num += 1
        assigned = f"CAP-{next_num:06d}"
        used_nums.add(next_num)
        next_num += 1
        return assigned

    entities: list[dict[str, Any]] = []
    for tool in sorted(manifest["tools"], key=lambda t: str(t["tool_name"])):
        tname = str(tool["tool_name"])
        eid = _alloc_id(tname)
        slug = f"cap-{app_id.replace('_', '-')}-{tname.replace('_', '-')}"
        body: dict[str, Any] = {
            "app_id": app_id,
            "tool_name": tname,
            "app_version_range": str(tool.get("app_version_range") or fallback_range),
            "input_schema": dict(tool["input_schema"]),
            "output_schema": dict(tool["output_schema"]),
            "autonomy": str(tool["autonomy"]),
            "idempotent": bool(tool["idempotent"]),
            "reads_writes": list(tool["reads_writes"]),
            "outputs": list(tool["outputs"]),
            "errors": list(tool["errors"]),
        }
        if tool.get("est_cost") is not None:
            body["est_cost"] = tool["est_cost"]
        if tool.get("operation_ids"):
            body["operation_ids"] = sorted(str(o) for o in tool["operation_ids"])

        entities.append(
            {
                "entity_id": eid,
                "kind": "capability",
                "slug": slug,
                "version": version,
                "canonical_lang": "en",
                "status": status,
                "visibility": str(tool.get("visibility") or "public"),
                "exposure": str(tool.get("exposure") or "full"),
                "app_ids": [app_id],
                "product_modules": list(tool.get("product_modules", [])),
                "domains": [str(tool["stage"])],
                "label": f"{app_id}.{tname}",
                "summary": str(tool["description"]),
                "body": body,
                "review": {"verification_level": "verified"},
                "ip_clearance": "proprietary",
            }
        )

    return entities
