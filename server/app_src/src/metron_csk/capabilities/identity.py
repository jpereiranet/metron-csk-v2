"""Fixed identifiers and versions of application capabilities.

Entity ids are immutable, so they cannot depend on which tools an application has today.
``knowledge/contracts/capability_ids.yaml`` records them per application and tool;
``scripts/sync_app_contract.py`` adds new tools and raises the version of those that changed.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from metron_csk.capabilities.manifest import ingest_manifest
from metron_csk.logic.vocabulary import StateVocabulary

REGISTRY_NAME = "capability_ids.yaml"
Registry = dict[str, dict[str, dict[str, str]]]
"""``{app_id: {tool_name: {"id": "CAP-…", "version": "x.y.z"}}}``."""


def load_registry(path: Path) -> Registry:
    data: Registry = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    ids = [entry["id"] for tools in data.values() for entry in tools.values()]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path.name}: two tools share an id")
    return data


def save_registry(path: Path, registry: Registry) -> None:
    header = "# Fixed capability ids and versions; ids are never reused. See scripts/sync_app_contract.py.\n"
    path.write_text(header + yaml.safe_dump(registry, sort_keys=True), encoding="utf-8", newline="\n")


def update_registry(
    registry: Registry, manifest: Mapping[str, Any], previous: Mapping[str, Any] | None
) -> tuple[list[str], list[str]]:
    """Register new tools and raise the minor version of changed ones. Returns ``(added, changed)``."""
    tools = registry.setdefault(str(manifest["app_id"]), {})
    before = {t["tool_name"]: t for t in (previous or {}).get("tools", [])}
    used = {int(entry["id"][4:]) for entries in registry.values() for entry in entries.values()}
    # Each application keeps its own range: continue after its highest id, skipping any taken one.
    number = max((int(entry["id"][4:]) for entry in tools.values()), default=max(used, default=0))
    added: list[str] = []
    changed: list[str] = []
    for tool in sorted(manifest["tools"], key=lambda t: str(t["tool_name"])):
        name = str(tool["tool_name"])
        if name not in tools:
            number += 1
            while number in used:
                number += 1
            used.add(number)
            tools[name] = {"id": f"CAP-{number:06d}", "version": "1.0.0"}
            added.append(name)
        elif name in before and before[name] != tool:
            major, minor, _ = (int(part) for part in tools[name]["version"].split("."))
            tools[name]["version"] = f"{major}.{minor + 1}.0"
            changed.append(name)
    return added, changed


def ingest_app_manifest(
    manifest: Mapping[str, Any], vocab: StateVocabulary, registry: Registry
) -> list[dict[str, Any]]:
    """Capability entities of ``manifest`` with their registered ids and versions."""
    app_id = str(manifest["app_id"])
    tools = registry.get(app_id, {})
    missing = sorted(str(t["tool_name"]) for t in manifest["tools"] if t["tool_name"] not in tools)
    if missing:
        raise ValueError(
            f"Tools of {app_id} without a registered id: {missing}. Run scripts/sync_app_contract.py."
        )
    entities = ingest_manifest(manifest, vocab, cap_id_map={name: e["id"] for name, e in tools.items()})
    for entity in entities:
        entity["version"] = tools[entity["body"]["tool_name"]]["version"]
    return entities
