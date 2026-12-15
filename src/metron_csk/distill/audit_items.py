"""Full per-item audit in batches (design F2): one verdict per ``item_key``, coverage enforced.

Each module is audited in batches with explicit item keys. A batch whose answer misses keys is
retried once for the missing ones; whatever is still missing stays ``unaudited`` (and is therefore
excluded downstream). Only items that already passed the deterministic Gate 1 are audited.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from metron_csk.distill.gates import _iter_evidence_items
from metron_csk.distill.items import ItemRecord
from metron_csk.distill.openrouter import (
    DistillationConfig,
    LlmTransport,
    _build_openrouter_payload,
    _invoke_with_cache,
)
from metron_csk.distill.prepare import PreparedDocument
from metron_csk.distill.prompts import load_prompt_template

VERDICTS = [
    "supported",
    "partially_supported",
    "unsupported",
    "wrong_value",
    "wrong_unit",
    "wrong_locator",
    "quote_not_verbatim",
    "missing_condition",
    "overgeneralized",
    "wrong_origin",
]


@dataclass(slots=True)
class ItemAuditResult:
    source_id: str
    verdicts: dict[str, dict[str, Any]] = field(default_factory=dict)
    audited: int = 0
    missing: list[str] = field(default_factory=list)
    unknown_keys: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    cost_usd: float = 0.0

    def to_json(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in self.__slots__}  # type: ignore[attr-defined]


def item_audit_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "required": ["verdicts"],
        "additionalProperties": False,
        "properties": {
            "verdicts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["item_key", "verdict", "reason", "checked_page"],
                    "additionalProperties": False,
                    "properties": {
                        "item_key": {"type": "string", "minLength": 1},
                        "verdict": {"type": "string", "enum": VERDICTS},
                        "reason": {"type": "string", "minLength": 1},
                        "checked_page": {"type": "integer", "minimum": 1},
                    },
                },
            }
        },
    }


def select_items_to_audit(
    dr: Mapping[str, Any], records: Sequence[ItemRecord]
) -> dict[str, list[tuple[str, Mapping[str, Any]]]]:
    """Items that passed Gate 1 and whose dependencies hold, grouped by module: (item_key, item)."""
    by_ref = {ref: item for _, ref, item in _iter_evidence_items(dr)}
    out: dict[str, list[tuple[str, Mapping[str, Any]]]] = {}
    for rec in records:
        if rec.g1 == "fail" or not rec.deps_ok:
            continue
        out.setdefault(rec.module, []).append((rec.item_key, by_ref[rec.item_ref]))
    return out


def _batches(
    items: Sequence[tuple[str, Mapping[str, Any]]], size: int
) -> list[list[tuple[str, Mapping[str, Any]]]]:
    return [list(items[i : i + size]) for i in range(0, len(items), size)]


def build_item_audit_messages(
    prepared: PreparedDocument, module: str, batch: Sequence[tuple[str, Mapping[str, Any]]]
) -> list[dict[str, Any]]:
    import json

    payload = [{"item_key": k, **dict(item)} for k, item in batch]
    tmpl = load_prompt_template("audit_items.txt")
    text = tmpl.format(
        paginated_text="\x00",
        module=module,
        items_json=json.dumps(payload, ensure_ascii=False),
    )
    prefix, suffix = text.split("\x00", 1)
    # The source text is a stable prefix shared by every batch of the document: cacheable.
    cached = prefix + prepared.to_paginated_text()
    return [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": cached, "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": suffix},
            ],
        }
    ]


def audit_items(
    dr: Mapping[str, Any],
    records: Sequence[ItemRecord],
    prepared: PreparedDocument,
    config: DistillationConfig,
    transport: LlmTransport,
    *,
    batch_size: int = 40,
    cache_dir: Path | None = None,
    run_log_path: Path | None = None,
    supports_temperature: bool = False,
) -> ItemAuditResult:
    result = ItemAuditResult(source_id=prepared.source_id)
    for module, items in select_items_to_audit(dr, records).items():
        for batch in _batches(items, batch_size):
            pending = list(batch)
            for attempt in (1, 2):  # second attempt only re-asks for keys the model skipped
                if not pending:
                    break
                payload = _build_openrouter_payload(
                    model=config.auditor_model,
                    messages=build_item_audit_messages(prepared, module, pending),
                    schema_name="item_audit",
                    json_schema=item_audit_schema(),
                    max_tokens=config.max_tokens,
                    restricted_license=config.restricted_license,
                    supports_temperature=supports_temperature,
                    reasoning_effort=config.p2_reasoning_effort,
                )
                try:
                    resp, rec = _invoke_with_cache(
                        source_id=prepared.source_id,
                        pass_name="P2_items",
                        module=module,
                        payload=payload,
                        input_sha256=prepared.input_sha256,
                        attempt=attempt,
                        transport=transport,
                        cache_dir=cache_dir,
                        run_log_path=run_log_path,
                    )
                except (ValueError, RuntimeError) as exc:
                    result.errors.append(f"{module}: {type(exc).__name__}: {str(exc)[:100]}")
                    break
                result.cost_usd += rec.cost_usd
                asked = {k for k, _ in pending}
                for v in resp.get("verdicts", []):
                    key = str(v.get("item_key", ""))
                    if key not in asked:
                        result.unknown_keys.append(key)
                    elif key not in result.verdicts:
                        result.verdicts[key] = {
                            "verdict": v["verdict"],
                            "reason": v["reason"],
                            "checked_page": v["checked_page"],
                        }
                pending = [(k, it) for k, it in pending if k not in result.verdicts]
            result.missing.extend(k for k, _ in pending)
    result.audited = len(result.verdicts)
    return result
