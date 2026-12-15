"""Modular JSON schemas for Distillation Record A-F, Audit P2, and Arbitrator P2b (M4)."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

DEFAULT_SCHEMAS_DIR = Path(__file__).resolve().parents[3] / "schemas"


_GRAMMAR_BLOATING_KEYS: frozenset[str] = frozenset(
    {"minLength", "maxLength", "minItems", "maxItems", "minimum", "maximum", "pattern"}
)


def _strip_grammar_bounds(node: Any) -> Any:
    """Remove length/range/pattern bounds that bloat strict LLM CFG grammars."""
    if isinstance(node, list):
        return [_strip_grammar_bounds(item) for item in node]
    if not isinstance(node, dict):
        return node
    return {
        k: _strip_grammar_bounds(v)
        for k, v in node.items()
        if k not in _GRAMMAR_BLOATING_KEYS
    }


def _collect_refs(node: Any, out: set[str]) -> None:
    if isinstance(node, list):
        for item in node:
            _collect_refs(item, out)
    elif isinstance(node, dict):
        if "$ref" in node:
            ref = str(node["$ref"])
            if ref.startswith("#/$defs/"):
                out.add(ref.split("#/$defs/", 1)[1])
        for v in node.values():
            _collect_refs(v, out)


def load_dr_schema() -> dict[str, Any]:
    """Load the full Distillation Record JSON Schema."""
    path = DEFAULT_SCHEMAS_DIR / "distillation-record.schema.json"
    return dict(json.loads(path.read_text(encoding="utf-8")))


def load_audit_schema() -> dict[str, Any]:
    """Load the Pass 2 Audit Verdict JSON Schema."""
    path = DEFAULT_SCHEMAS_DIR / "distillation-audit.schema.json"
    return dict(json.loads(path.read_text(encoding="utf-8")))


def get_module_json_schema(module: str) -> dict[str, Any]:
    """Return a self-contained strict JSON schema for a single DR module (A..F)."""
    mod = module.upper()
    if mod == "F":
        return {
            "type": "object",
            "required": ["links", "proposed_rules", "proposed_vocabulary", "operational_summary"],
            "additionalProperties": False,
            "properties": {
                "links": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["claim_key", "target_id", "relation", "rationale", "confidence"],
                        "additionalProperties": False,
                        "properties": {
                            "claim_key": {"type": "string"},
                            "target_id": {"type": ["string", "null"]},
                            "relation": {
                                "type": "string",
                                "enum": [
                                    "supports",
                                    "contradicts",
                                    "refines",
                                    "defines_threshold_for",
                                    "motivates",
                                    "benchmark_only",
                                    "diagnostic_reference",
                                ],
                            },
                            "rationale": { "type": "string" },
                            "confidence": { "type": "number" },
                        },
                    },
                },
                "proposed_rules": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["claim_keys", "rule_sketch", "scope", "notes"],
                        "additionalProperties": False,
                        "properties": {
                            "claim_keys": { "type": "array", "items": { "type": "string" } },
                            "rule_sketch": { "type": "string" },
                            "scope": { "type": "string" },
                            "notes": { "type": "string" },
                        },
                    },
                },
                "proposed_vocabulary": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["name", "kind", "unit", "rationale"],
                        "additionalProperties": False,
                        "properties": {
                            "name": { "type": "string" },
                            "kind": { "type": "string", "enum": ["variable", "metric"] },
                            "unit": { "type": ["string", "null"] },
                            "rationale": { "type": "string" },
                        },
                    },
                },
                "operational_summary": { "type": "string" },
            },
        }

    if mod not in {"A", "B", "C", "D", "E"}:
        raise ValueError(f"Unknown DR module {module!r}; expected A..F")

    full = load_dr_schema()
    defs: dict[str, Any] = full["$defs"]
    mod_def = deepcopy(defs[f"module{mod}"])
    needed: set[str] = set()
    pending: set[str] = set()
    _collect_refs(mod_def, pending)
    while pending:
        ref_name = pending.pop()
        if ref_name in needed or ref_name not in defs:
            continue
        needed.add(ref_name)
        _collect_refs(defs[ref_name], pending)
    if needed:
        mod_def["$defs"] = {k: deepcopy(defs[k]) for k in sorted(needed)}
    return dict(_strip_grammar_bounds(mod_def))


def get_arbitrator_json_schema() -> dict[str, Any]:
    """Return strict JSON schema for Pass 2b frontier arbitrator resolution."""
    return {
        "type": "object",
        "required": ["resolutions"],
        "additionalProperties": False,
        "properties": {
            "resolutions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["item_ref", "confirmed", "resolution", "notes", "checked_page"],
                    "additionalProperties": False,
                    "properties": {
                        "item_ref": { "type": "string" },
                        "confirmed": { "type": "boolean" },
                        "resolution": {
                            "type": "string",
                            "enum": ["keep", "corrected", "disputed"],
                        },
                        "notes": { "type": "string" },
                        "checked_page": { "type": "integer", "minimum": 1 },
                    },
                },
            }
        },
    }
