"""Load state_vars vocabularies from YAML into StateVocabulary and VAR entities (M3)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from metron_csk.logic import (
    StateVar,
    StateVocabulary,
    ValueType,
    VarScope,
    VarSource,
)


def load_vocabulary_yaml(
    path: Path,
    *,
    status: str = "reviewed",
    visibility: str = "public",
    exposure: str = "full",
) -> tuple[StateVocabulary, list[dict[str, Any]]]:
    """Load a *.state_vars.yaml file into (StateVocabulary, VAR-* entity dicts)."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    app_id = str(raw["app_id"])
    version = str(raw.get("version", "1.0.0"))
    state_vars: list[StateVar] = []
    entities: list[dict[str, Any]] = []

    for item in raw["variables"]:
        var_name = str(item["var_name"])
        eid = str(item["entity_id"])
        enum_vals = tuple(str(x) for x in item.get("enum_values", []) or [])
        sv = StateVar(
            var_name=var_name,
            value_type=ValueType(str(item["value_type"])),
            enum_values=enum_vals,
            unit=item.get("unit"),
            min_value=item.get("min_value"),
            max_value=item.get("max_value"),
            scope=VarScope(str(item["scope"])) if item.get("scope") else None,
            source=VarSource(str(item["source"])) if item.get("source") else None,
            entity_id=eid,
        )
        state_vars.append(sv)

        body: dict[str, Any] = {
            "var_name": var_name,
            "value_type": sv.value_type.value,
        }
        if sv.enum_values:
            body["enum_values"] = list(sv.enum_values)
        if sv.unit is not None:
            body["unit"] = sv.unit
        if sv.min_value is not None:
            body["min_value"] = sv.min_value
        if sv.max_value is not None:
            body["max_value"] = sv.max_value
        if sv.scope is not None:
            body["scope"] = sv.scope.value
        if sv.source is not None:
            body["source"] = sv.source.value

        slug = f"var-{var_name.replace('.', '-').replace('_', '-')}"
        entities.append(
            {
                "entity_id": eid,
                "kind": "variable",
                "slug": slug,
                "version": version,
                "canonical_lang": "en",
                "status": status,
                "visibility": visibility,
                "exposure": exposure,
                "app_ids": [app_id],
                "product_modules": list(item.get("product_modules", [])),
                "domains": list(item.get("domains", ["core"])),
                "label": str(item["label"]),
                "summary": str(item["summary"]),
                "body": body,
                "review": {"verification_level": "verified"},
                "ip_clearance": "proprietary",
            }
        )

    return StateVocabulary(state_vars), entities
