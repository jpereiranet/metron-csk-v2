"""The tools an application offers, reduced to what a decision point may rely on.

A decision point names application tools (``before``) and sets some of their arguments. The
application exports a full capability manifest; this module keeps the part that decides whether
those names and values are still valid: tool names, parameter names, their JSON types and, where
the application declares them, the accepted values.

It is generated from the manifest and never written by hand (see ``scripts/sync_app_contract.py``).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

CONTRACT_SUFFIX = ".tools.json"


def _types(schema: Mapping[str, Any]) -> list[str]:
    found: list[str] = []
    declared = schema.get("type")
    if isinstance(declared, str):
        found.append(declared)
    elif isinstance(declared, list):
        found.extend(str(t) for t in declared)
    for branch in (*schema.get("anyOf", ()), *schema.get("oneOf", ())):
        if isinstance(branch, Mapping):
            found.extend(_types(branch))
    return sorted(set(found))


def _enum(schema: Mapping[str, Any]) -> list[Any] | None:
    if isinstance(schema.get("enum"), list):
        return list(schema["enum"])
    for branch in (*schema.get("anyOf", ()), *schema.get("oneOf", ())):
        if isinstance(branch, Mapping) and isinstance(branch.get("enum"), list):
            return list(branch["enum"])
    return None


def contract_from_manifest(manifest: Mapping[str, Any]) -> dict[str, Any]:
    """Reduce an application capability manifest to its tool contract (deterministic)."""
    tools: dict[str, Any] = {}
    for tool in sorted(manifest["tools"], key=lambda t: str(t["tool_name"])):
        properties = tool.get("input_schema", {}).get("properties", {})
        tools[str(tool["tool_name"])] = {
            "params": {
                str(name): {"types": _types(spec), "enum": _enum(spec)}
                for name, spec in sorted(properties.items())
            }
        }
    return {
        "app_id": str(manifest["app_id"]),
        "app_version": str(manifest["app_version"]),
        "capability_digest": str(manifest["capability_digest"]),
        "tools": tools,
    }


def load_contracts(directory: Path) -> dict[str, dict[str, Any]]:
    """The tool contract of every application that has one, by ``app_id``."""
    contracts: dict[str, dict[str, Any]] = {}
    if directory.is_dir():
        for path in sorted(directory.glob(f"*{CONTRACT_SUFFIX}")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            contracts[str(doc["app_id"])] = dict(doc["tools"])
    return contracts
