"""Deterministic schema salvage for extracted Distillation Records.

A single malformed item (a ``"..."`` quote, a free-form claim key) must not discard a whole source.
Claim keys are renumbered and any other list item that violates the schema is pruned; errors that are
not confined to a list item leave the record unsalvageable. No network, no model calls.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Mapping
from typing import Any

import jsonschema

from metron_csk.distill.schemas import load_dr_schema

_CLAIM_KEY_RE = re.compile(r"^C-[0-9]{3,}$")


def salvage_record(dr: Mapping[str, Any]) -> tuple[dict[str, Any] | None, int]:
    """Return ``(schema-valid copy or None, number of pruned list items)``."""
    out: dict[str, Any] = copy.deepcopy(dict(dr))
    claims = (out.get("module_e") or {}).get("claims") or []
    keys = [c.get("claim_key") for c in claims if isinstance(c, dict)]
    if len(set(map(str, keys))) != len(keys) or not all(_CLAIM_KEY_RE.match(str(k)) for k in keys):
        for n, claim in enumerate((c for c in claims if isinstance(c, dict)), start=1):
            claim["claim_key"] = f"C-{n:03d}"

    validator = jsonschema.Draft202012Validator(load_dr_schema())
    pruned = 0
    while True:
        error = next(iter(validator.iter_errors(out)), None)
        if error is None:
            return out, pruned
        path = list(error.absolute_path)
        depth = max((i for i, part in enumerate(path) if isinstance(part, int)), default=None)
        if depth is None:
            return None, pruned
        parent: Any = out
        for part in path[:depth]:
            parent = parent[part]
        del parent[path[depth]]
        pruned += 1
