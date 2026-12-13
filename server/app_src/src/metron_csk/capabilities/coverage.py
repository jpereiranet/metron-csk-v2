"""Manifest-to-CAP coverage and app_version_range compatibility verification (M3)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from metron_csk.capabilities.versioning import is_version_compatible


@dataclass(frozen=True, slots=True)
class SignatureMismatch:
    """Describes a contract drift between a manifest tool and a CAP entity."""

    tool_name: str
    entity_id: str
    differing_fields: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CoverageReport:
    """Bijection and signature parity result between manifest tools and CAP entities."""

    ok: bool
    missing_in_csk: tuple[str, ...]
    extra_in_csk: tuple[str, ...]
    signature_mismatches: tuple[SignatureMismatch, ...]


def _sorted_rw(items: Sequence[Mapping[str, Any]]) -> list[tuple[str, str]]:
    return sorted((str(x["var_name"]), str(x["mode"])) for x in items)


def _sorted_outputs(items: Sequence[Mapping[str, Any]]) -> list[tuple[str, str, str | None]]:
    return sorted(
        (str(x["json_path"]), str(x["var_name"]), x.get("metric_id"))
        for x in items
    )


def _sorted_errors(items: Sequence[Mapping[str, Any]]) -> list[tuple[str, str, Any]]:
    return sorted(
        (str(x["error_code"]), str(x["meaning"]), x.get("remedy"))
        for x in items
    )


def check_manifest_coverage(
    manifest: Mapping[str, Any],
    cap_entities: Sequence[Mapping[str, Any]],
) -> CoverageReport:
    """Enforce 100% coverage and signature parity between manifest tools and CAP entities."""
    app_id = str(manifest["app_id"])
    manifest_tools: dict[str, Mapping[str, Any]] = {
        str(t["tool_name"]): t for t in manifest["tools"]
    }

    cap_by_tool: dict[str, Mapping[str, Any]] = {}
    for ent in cap_entities:
        if ent.get("kind") != "capability":
            continue
        body = ent.get("body", {})
        if str(body.get("app_id")) != app_id:
            continue
        cap_by_tool[str(body["tool_name"])] = ent

    missing = tuple(sorted(set(manifest_tools) - set(cap_by_tool)))
    extra = tuple(sorted(set(cap_by_tool) - set(manifest_tools)))
    mismatches: list[SignatureMismatch] = []

    for tool_name in sorted(set(manifest_tools) & set(cap_by_tool)):
        m_tool = manifest_tools[tool_name]
        c_ent = cap_by_tool[tool_name]
        c_body = c_ent["body"]
        diffs: list[str] = []

        if m_tool["input_schema"] != c_body["input_schema"]:
            diffs.append("input_schema")
        if m_tool["output_schema"] != c_body["output_schema"]:
            diffs.append("output_schema")
        if str(m_tool["autonomy"]) != str(c_body["autonomy"]):
            diffs.append("autonomy")
        if bool(m_tool["idempotent"]) != bool(c_body["idempotent"]):
            diffs.append("idempotent")
        if _sorted_rw(m_tool.get("reads_writes", [])) != _sorted_rw(c_body.get("reads_writes", [])):
            diffs.append("reads_writes")
        if _sorted_outputs(m_tool.get("outputs", [])) != _sorted_outputs(c_body.get("outputs", [])):
            diffs.append("outputs")
        if _sorted_errors(m_tool.get("errors", [])) != _sorted_errors(c_body.get("errors", [])):
            diffs.append("errors")

        if diffs:
            mismatches.append(
                SignatureMismatch(
                    tool_name=tool_name,
                    entity_id=str(c_ent["entity_id"]),
                    differing_fields=tuple(diffs),
                )
            )

    ok = not missing and not extra and not mismatches
    return CoverageReport(
        ok=ok,
        missing_in_csk=missing,
        extra_in_csk=extra,
        signature_mismatches=tuple(mismatches),
    )


def check_app_version_compatibility(
    app_version: str,
    cap_entities: Sequence[Mapping[str, Any]],
) -> list[tuple[str, str, str]]:
    """Return list of (entity_id, tool_name, app_version_range) incompatible with app_version."""
    incompatible: list[tuple[str, str, str]] = []
    for ent in cap_entities:
        if ent.get("kind") != "capability":
            continue
        body = ent["body"]
        v_range = str(body["app_version_range"])
        if not is_version_compatible(app_version, v_range):
            incompatible.append(
                (str(ent["entity_id"]), str(body["tool_name"]), v_range)
            )
    return incompatible
