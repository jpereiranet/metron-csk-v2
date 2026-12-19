"""Add the authored procedures and the application capabilities to a release bundle (ADR 0019).

- ``knowledge/procedures/*.yaml``: ``GOL``, ``MTH``, ``RUL`` and ``VAR`` entities the actor executes.
- ``knowledge/contracts/*.manifest.json``: the capability manifest exported by each application.
  Capabilities keep their id; a tool whose description or annotations changed gets a new version.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from metron_csk.capabilities.manifest import ingest_manifest
from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml


def _next_minor(version: str) -> str:
    major, minor, _ = (int(part) for part in version.split("-")[0].split("."))
    return f"{major}.{minor + 1}.0"


def add_procedure_knowledge(bundle: dict[str, Any], knowledge_root: Path) -> list[str]:
    """Add capabilities and procedures to ``bundle`` in place; returns the ids of the goals added."""
    entities: list[dict[str, Any]] = bundle["entities"]
    position = {str(e["entity_id"]): i for i, e in enumerate(entities)}

    def put(entity: dict[str, Any]) -> None:
        entity_id = str(entity["entity_id"])
        if entity_id in position:
            entities[position[entity_id]] = entity
        else:
            position[entity_id] = len(entities)
            entities.append(entity)

    for path in sorted((knowledge_root / "contracts").glob("*.manifest.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        app_id = str(manifest["app_id"])
        vocab, _ = load_vocabulary_yaml(knowledge_root / "vocabularies" / f"{app_id}.state_vars.yaml")
        known = {
            str(e["body"]["tool_name"]): e
            for e in entities
            if e["kind"] == "capability" and e["body"]["app_id"] == app_id
        }
        # Ids of every capability in the bundle are taken, whatever application they belong to.
        capability_ids = [str(e["entity_id"]) for e in entities if e["kind"] == "capability"]
        taken = {f"other:{entity_id}": entity_id for entity_id in capability_ids}
        id_map = {**taken, **{tool: str(e["entity_id"]) for tool, e in known.items()}}
        for capability in ingest_manifest(manifest, vocab, cap_id_map=id_map):
            previous = known.get(capability["body"]["tool_name"])
            if previous is not None:
                if previous["body"] == capability["body"]:
                    continue
                capability["version"] = _next_minor(str(previous["version"]))
            put(capability)

    goals: list[str] = []
    for path in sorted((knowledge_root / "procedures").glob("*.yaml")):
        for item in yaml.safe_load(path.read_text(encoding="utf-8")):
            envelope = {
                "version": "1.0.0",
                "canonical_lang": "en",
                # Development auto-approval (ADR 0006): a person still has to review these.
                "status": "reviewed",
                "visibility": "licensed",
                "exposure": "full",
                "app_ids": ["camera_calibration"],
                "product_modules": ["core_science"],
                "domains": ["colorimetry"],
                "label": item["slug"],
                "summary": item["slug"],
                "review": {"reviewer": "auto_dev", "verification_level": "pending_visual_check"},
                "ip_clearance": "proprietary",
            }
            put({**envelope, **item})
            if item["kind"] == "goal":
                goals.append(str(item["entity_id"]))
    return goals
