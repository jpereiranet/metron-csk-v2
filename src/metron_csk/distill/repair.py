"""Targeted symbol repair (design F3): define equation variables missing from Module B.

Only the symbols that equations use but Module B never defined are requested, in one call per
source. The model may answer "unresolved" (the source does not define the symbol); nothing is
inferred. Every returned symbol must pass the deterministic Gate 1 (verbatim evidence) or it is
dropped. The input record is never mutated and nothing is promoted.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from metron_csk.distill.gates import run_gate1
from metron_csk.distill.openrouter import (
    DistillationConfig,
    LlmTransport,
    _build_openrouter_payload,
    _invoke_with_cache,
)
from metron_csk.distill.prepare import PreparedDocument
from metron_csk.distill.prompts import load_prompt_template
from metron_csk.distill.schemas import get_module_json_schema


@dataclass(slots=True)
class RepairReport:
    source_id: str
    requested: list[str] = field(default_factory=list)
    repaired: list[str] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    rejected_by_gate: list[str] = field(default_factory=list)
    ignored_unrequested: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    cost_usd: float = 0.0

    def to_json(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in self.__slots__}  # type: ignore[attr-defined]


def missing_symbols(dr: Mapping[str, Any]) -> list[str]:
    """Equation variables with no entry in ``module_b.symbols`` (sorted, distinct)."""
    module_b = dr.get("module_b", {})
    defined = {str(s["symbol"]) for s in module_b.get("symbols", [])}
    out: set[str] = set()
    for eq in module_b.get("equations", []):
        out.update(str(v) for v in eq.get("variables", []) if str(v) not in defined)
    return sorted(out)


def repair_response_schema() -> dict[str, Any]:
    base = get_module_json_schema("B")
    symbol_item = base["properties"]["symbols"]["items"]
    return {
        "type": "object",
        "required": ["symbols", "unresolved"],
        "additionalProperties": False,
        "properties": {
            "symbols": {"type": "array", "items": symbol_item},
            "unresolved": {"type": "array", "items": {"type": "string"}},
        },
        "$defs": base["$defs"],
    }


def build_symbol_repair_messages(
    prepared: PreparedDocument, dr: Mapping[str, Any], missing: list[str]
) -> list[dict[str, Any]]:
    wanted = set(missing)
    eqs = [
        {"id": e["id"], "latex": e["latex"], "variables": [v for v in e["variables"] if v in wanted]}
        for e in dr["module_b"]["equations"]
        if wanted.intersection(e.get("variables", []))
    ]
    content = load_prompt_template("repair_symbols.txt").format(
        paginated_text=prepared.to_paginated_text(),
        equations_json=json.dumps(eqs, ensure_ascii=False),
        missing_json=json.dumps(missing, ensure_ascii=False),
    )
    return [{"role": "user", "content": content}]


def merge_repaired_symbols(
    dr: Mapping[str, Any],
    response: Mapping[str, Any],
    prepared: PreparedDocument,
    missing: list[str],
    *,
    source_id: str = "",
) -> tuple[dict[str, Any], RepairReport]:
    """Pure part of the repair: filter, merge and gate the model response."""
    report = RepairReport(source_id=source_id, requested=list(missing))
    wanted = set(missing)
    merged = deepcopy(dict(dr))
    symbols: list[dict[str, Any]] = merged["module_b"]["symbols"]
    base_len = len(symbols)
    seen: set[str] = set()
    for sym in response.get("symbols", []):
        name = str(sym.get("symbol", ""))
        if name not in wanted or name in seen:
            report.ignored_unrequested.append(name)
            continue
        seen.add(name)
        symbols.append(dict(sym))
    gate = run_gate1(merged, prepared)
    bad_idx: set[int] = set()
    for iss in gate.issues:
        if iss.code in {"schema_error", "quote_not_verbatim", "invalid_page", "locator_mismatch"}:
            for i in range(base_len, len(symbols)):
                if iss.item_ref.startswith(f"module_b.symbols[{i}]") or iss.item_ref.startswith(
                    f"module_b.symbols.{i}"
                ):
                    bad_idx.add(i)
    if "schema_invalid" in gate.flags:  # a malformed addition must not poison the record
        bad_idx.update(range(base_len, len(symbols)))
    kept: list[dict[str, Any]] = []
    for i, sym in enumerate(symbols):
        if i < base_len or i not in bad_idx:
            kept.append(sym)
        else:
            report.rejected_by_gate.append(str(sym["symbol"]))
    merged["module_b"]["symbols"] = kept
    report.repaired = [str(s["symbol"]) for s in kept[base_len:]]
    answered = set(report.repaired) | set(report.rejected_by_gate)
    report.unresolved = sorted(
        {str(u) for u in response.get("unresolved", []) if str(u) in wanted} | (wanted - answered)
    )
    return merged, report


def repair_symbols(
    dr: Mapping[str, Any],
    prepared: PreparedDocument,
    config: DistillationConfig,
    transport: LlmTransport,
    *,
    cache_dir: Path | None = None,
    run_log_path: Path | None = None,
    supports_temperature: bool = False,
    batch_size: int = 20,
) -> tuple[dict[str, Any], RepairReport]:
    """Repair in batches of ``batch_size`` symbols; a failing batch leaves its symbols unresolved."""
    missing = missing_symbols(dr)
    total = RepairReport(source_id=prepared.source_id, requested=list(missing))
    current: dict[str, Any] = deepcopy(dict(dr))
    for start in range(0, len(missing), batch_size):
        chunk = missing[start : start + batch_size]
        payload = _build_openrouter_payload(
            model=config.extractor_model,
            messages=build_symbol_repair_messages(prepared, current, chunk),
            schema_name="symbol_repair",
            json_schema=repair_response_schema(),
            max_tokens=config.max_tokens,
            restricted_license=config.restricted_license,
            supports_temperature=supports_temperature,
            reasoning_effort=config.p1_reasoning_effort,
        )
        try:
            response, rec = _invoke_with_cache(
                source_id=prepared.source_id,
                pass_name="P1_symbol_repair",
                module="B",
                payload=payload,
                input_sha256=prepared.input_sha256,
                attempt=1,
                transport=transport,
                cache_dir=cache_dir,
                run_log_path=run_log_path,
            )
        except (ValueError, RuntimeError) as exc:  # includes JSON decoding errors
            total.errors.append(f"{type(exc).__name__}: {str(exc)[:120]}")
            total.unresolved.extend(chunk)
            continue
        current, rep = merge_repaired_symbols(
            current, response, prepared, chunk, source_id=prepared.source_id
        )
        total.repaired.extend(rep.repaired)
        total.unresolved.extend(rep.unresolved)
        total.rejected_by_gate.extend(rep.rejected_by_gate)
        total.ignored_unrequested.extend(rep.ignored_unrequested)
        total.cost_usd += rec.cost_usd
    total.unresolved = sorted(set(total.unresolved))
    return current, total
