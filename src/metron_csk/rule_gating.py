"""Scope the steps each rule gates, as new rule versions added to a release (ADR 0017)."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

from metron_csk.logic import StateVocabulary, validate_predicate_against_vocabulary


def apply_rule_gating(bundle: dict[str, Any], gating_dir: Path, vocab: StateVocabulary) -> tuple[str, ...]:
    """Give each listed rule a new version carrying ``applies_before`` / ``applies_when``.

    Raises ``ValueError`` for a rule, tool or state variable the release does not know: a wrong scope
    would silently switch a safety rule off.
    """
    entities: list[dict[str, Any]] = bundle["entities"]
    position = {str(e["entity_id"]): i for i, e in enumerate(entities)}
    tools = {str(e["body"]["tool_name"]) for e in entities if e["kind"] == "capability"}
    changed: list[str] = []
    for path in sorted(gating_dir.glob("*.gating.yaml")):
        for item in yaml.safe_load(path.read_text(encoding="utf-8"))["rules"]:
            eid = str(item["id"])
            if eid not in position or entities[position[eid]]["kind"] != "rule":
                raise ValueError(f"{path.name}: {eid} is not a rule of the release")
            before = list(item.get("applies_before", []))
            unknown = sorted(set(before) - tools)
            if not before or unknown:
                raise ValueError(f"{path.name}: {eid} needs known tools in applies_before, not {unknown}")
            entity = deepcopy(entities[position[eid]])
            previous, entity["version"] = str(entity["version"]), str(item["version"])
            entity["body"]["applies_before"] = before
            when = item.get("applies_when")
            if when is not None:
                issues = validate_predicate_against_vocabulary(when, vocab)
                if issues:
                    raise ValueError(f"{path.name}: {eid}: {'; '.join(i.message for i in issues)}")
                entity["body"]["applies_when"] = when
            entities[position[eid]] = entity
            # The translated texts are unchanged, so existing translations follow the new version.
            for translation in bundle.get("translations", []):
                if (str(translation["entity_id"]), str(translation["version"])) == (eid, previous):
                    translation["version"] = entity["version"]
            changed.append(eid)
    return tuple(changed)
