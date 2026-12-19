"""Add the authored procedures and the application capabilities to a release bundle (ADR 0019).

- ``knowledge/procedures/*.yaml``: ``GOL``, ``MTH``, ``RUL`` and ``VAR`` entities the actor executes.
- ``knowledge/contracts/*.manifest.json``: the capability manifest exported by each application.
  Ids and versions come from ``contracts/capability_ids.yaml``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from metron_csk.capabilities.identity import REGISTRY_NAME, ingest_app_manifest, load_registry
from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.logic.method_compiler import CompileError, compile_domain
from metron_csk.logic.vocabulary import StateVocabulary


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

    contracts = knowledge_root / "contracts"
    registry = load_registry(contracts / REGISTRY_NAME)
    for path in sorted(contracts.glob("*.manifest.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        vocab_path = knowledge_root / "vocabularies" / f"{manifest['app_id']}.state_vars.yaml"
        vocab, _ = load_vocabulary_yaml(vocab_path)
        for capability in ingest_app_manifest(manifest, vocab, registry):
            at = position.get(capability["entity_id"])
            if at is None or entities[at]["version"] != capability["version"]:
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
            if item["kind"] == "variable":
                # The server builds its vocabulary from public variables of no module, like the finding ones.
                envelope.update(visibility="public", product_modules=[])
            put({**envelope, **item})
            if item["kind"] == "goal":
                goals.append(str(item["entity_id"]))
    return goals


def check_procedures(bundle: Mapping[str, Any], vocab: StateVocabulary, goals: Sequence[str]) -> list[str]:
    """Problems that would stop the actor from walking one of ``goals``."""
    by_id = {str(e["entity_id"]): e for e in bundle["entities"]}
    issues: list[str] = []
    for goal_id in goals:
        goal = by_id[goal_id]
        try:
            compile_domain(bundle["entities"], vocab, app_id=goal["app_ids"][0], goal=goal["slug"])
        except CompileError as error:
            issues.extend(f"{goal['slug']}: {issue}" for issue in error.issues)
    return issues

