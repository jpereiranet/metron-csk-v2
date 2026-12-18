"""Turn the authored decision points and finding vocabularies into release entities (ADR 0008).

Sources of truth, both under ``knowledge/``:

- ``deliberation/*.yaml``: one decision point per file. A file either extends a diagnostic that
  already exists in the base release (new immutable version with a ``deliberation`` block) or
  declares a new diagnostic under ``entity``.
- ``vocabularies/*.findings.yaml``: the generated ``finding.*`` state variables.

``metron-studio publish`` and the local prototype server both build their knowledge through
:func:`add_deliberation_knowledge`, so what is tried locally is what gets published.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class DeliberationSummary:
    variables: int
    decision_points: tuple[str, ...]


def _variable_entity(item: Mapping[str, Any], app_id: str) -> dict[str, Any]:
    name = str(item["var_name"])
    tool = name.split(".")[1]
    return {
        "entity_id": str(item["entity_id"]),
        "kind": "variable",
        "slug": f"var-{name.replace('.', '-').replace('_', '-')}",
        "version": "1.0.0",
        "canonical_lang": "en",
        "status": "reviewed",
        "visibility": "public",
        "exposure": "full",
        "app_ids": [app_id],
        "product_modules": [],
        "domains": ["core"],
        "label": name,
        "summary": f"Value reported by the {app_id} tool '{tool}'. Generated from observed results.",
        "body": {"var_name": name, "value_type": str(item["value_type"])},
        "review": {"verification_level": "verified"},
        "ip_clearance": "proprietary",
    }


def _new_diagnostic(doc: Mapping[str, Any]) -> dict[str, Any]:
    decl = doc["entity"]
    return {
        "entity_id": str(doc["id"]),
        "kind": "diagnostic",
        "slug": str(decl["slug"]),
        "version": str(doc["version"]),
        "canonical_lang": "en",
        "status": "reviewed",
        "visibility": str(decl["visibility"]),
        "exposure": str(decl["exposure"]),
        "app_ids": list(decl["app_ids"]),
        "product_modules": list(decl["product_modules"]),
        "domains": list(decl["domains"]),
        "label": str(doc["label"]),
        "summary": str(decl["summary"]),
        "body": {
            "symptoms": list(decl["symptoms"]),
            "causes": list(decl["causes"]),
            "discriminating_checks": list(decl["discriminating_checks"]),
            "remedies": list(decl["remedies"]),
        },
        "review": {"reviewer": "auto_dev", "verification_level": "pending_visual_check"},
        "ip_clearance": "proprietary_formalization",
    }


def add_deliberation_knowledge(
    bundle: dict[str, Any], knowledge_root: Path, *, points_dir: Path | None = None
) -> DeliberationSummary:
    """Add finding variables and decision points to ``bundle`` in place."""
    entities: list[dict[str, Any]] = bundle["entities"]
    position = {str(e["entity_id"]): i for i, e in enumerate(entities)}

    def put(entity: dict[str, Any]) -> None:
        eid = str(entity["entity_id"])
        if eid in position:
            entities[position[eid]] = entity
        else:
            position[eid] = len(entities)
            entities.append(entity)

    variables = 0
    for path in sorted((knowledge_root / "vocabularies").glob("*.findings.yaml")):
        vocab = yaml.safe_load(path.read_text(encoding="utf-8"))
        for item in vocab["variables"]:
            put(_variable_entity(item, str(vocab["app_id"])))
            variables += 1

    ids: list[str] = []
    for path in sorted((points_dir or knowledge_root / "deliberation").glob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        eid = str(doc["id"])
        if "entity" in doc:
            entity = _new_diagnostic(doc)
        elif eid in position:
            entity = deepcopy(entities[position[eid]])
            previous, entity["version"] = str(entity["version"]), str(doc["version"])
            # The translated texts are unchanged, so existing translations follow the new version.
            for translation in bundle.get("translations", []):
                if (str(translation["entity_id"]), str(translation["version"])) == (eid, previous):
                    translation["version"] = entity["version"]
            entity["review"] = {"reviewer": "auto_dev", "verification_level": "pending_visual_check"}
        else:
            raise ValueError(f"{path.name}: {eid} is not in the base release and declares no 'entity'")
        if "deliberation" not in doc:  # knowledge only: the application is not stopped to ask
            entity["body"] = {k: v for k, v in entity["body"].items() if k != "deliberation"}
            put(entity)
            continue
        entity["body"] = {**entity["body"], "deliberation": doc["deliberation"]}
        put(entity)
        ids.append(eid)

    return DeliberationSummary(variables=variables, decision_points=tuple(ids))
