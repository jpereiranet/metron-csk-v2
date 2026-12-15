"""Targeted symbol repair (design F3) with an injected fake transport; no network."""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any

from metron_csk.distill.openrouter import DistillationConfig
from metron_csk.distill.repair import (
    merge_repaired_symbols,
    missing_symbols,
    repair_response_schema,
    repair_symbols,
)
from tests.test_distill import _sample_prepared, _valid_dr

GOOD_QUOTE = "Linear camera characterization maps sensor RGB to CIE XYZ."


def _dr_with_undefined(*names: str) -> dict[str, Any]:
    dr = _valid_dr()
    dr["module_b"]["equations"][0]["variables"] = ["M", *names]
    return dr


def _sym(name: str, quote: str = GOOD_QUOTE) -> dict[str, Any]:
    return {
        "symbol": name,
        "meaning": f"meaning of {name}",
        "dimension": None,
        "unit": None,
        "convention": None,
        "evidence": [
            {"page_printed": "1461", "page_pdf": 1, "locator": "s1", "quote": quote, "quote_kind": "text"}
        ],
    }


def test_missing_symbols_lists_only_undefined_variables() -> None:
    assert missing_symbols(_valid_dr()) == []
    assert missing_symbols(_dr_with_undefined("X", "Y")) == ["X", "Y"]


def test_merge_keeps_gated_symbols_and_reports_the_rest() -> None:
    dr = _dr_with_undefined("X", "Y", "Z")
    before = deepcopy(dr)
    response = {
        "symbols": [_sym("X"), _sym("Y", "A sentence that is nowhere in the source."), _sym("Q")],
        "unresolved": ["Z"],
    }
    merged, rep = merge_repaired_symbols(dr, response, _sample_prepared(), ["X", "Y", "Z"], source_id="S")
    assert dr == before  # input untouched
    assert rep.repaired == ["X"]
    assert rep.rejected_by_gate == ["Y"]
    assert rep.ignored_unrequested == ["Q"]
    assert rep.unresolved == ["Z"]
    assert [s["symbol"] for s in merged["module_b"]["symbols"]][-1] == "X"
    assert "Q" not in {s["symbol"] for s in merged["module_b"]["symbols"]}


def test_silence_from_the_model_counts_as_unresolved() -> None:
    merged, rep = merge_repaired_symbols(
        _dr_with_undefined("X"), {"symbols": [], "unresolved": []}, _sample_prepared(), ["X"]
    )
    assert rep.unresolved == ["X"] and rep.repaired == []
    assert missing_symbols(merged) == ["X"]


def test_repair_symbols_calls_transport_once_and_records_cost() -> None:
    calls: list[dict[str, Any]] = []

    def transport(payload: Any) -> dict[str, Any]:
        calls.append(dict(payload))
        body = {"symbols": [_sym("X")], "unresolved": []}
        return {
            "model": payload["model"],
            "choices": [{"message": {"content": json.dumps(body)}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.01},
        }

    cfg = DistillationConfig(extractor_model="google/gemini-test", auditor_model="anthropic/claude-test")
    merged, rep = repair_symbols(_dr_with_undefined("X"), _sample_prepared(), cfg, transport)
    assert len(calls) == 1
    assert calls[0]["response_format"]["json_schema"]["name"] == "symbol_repair"
    assert rep.repaired == ["X"] and rep.cost_usd == 0.01
    assert missing_symbols(merged) == []

    # Nothing missing: no model call at all.
    _, rep2 = repair_symbols(_valid_dr(), _sample_prepared(), cfg, transport)
    assert len(calls) == 1 and rep2.requested == []


def test_response_schema_is_strict_and_self_contained() -> None:
    sch = repair_response_schema()
    assert sch["additionalProperties"] is False
    assert "evidence" in sch["$defs"]


def test_batches_and_a_failing_batch_leaves_symbols_unresolved() -> None:
    names = [f"V{i}" for i in range(5)]
    seen: list[int] = []

    def transport(payload: Any) -> dict[str, Any]:
        seen.append(1)
        if len(seen) == 2:
            raise RuntimeError("boom")
        wanted = json.loads(payload["messages"][0]["content"].split("SYMBOLS TO RESOLVE")[1].split("\n")[1])
        body = {"symbols": [_sym(n) for n in wanted], "unresolved": []}
        return {"choices": [{"message": {"content": json.dumps(body)}}], "usage": {"cost": 0.01}}

    cfg = DistillationConfig(extractor_model="google/gemini-test", auditor_model="anthropic/claude-test")
    merged, rep = repair_symbols(_dr_with_undefined(*names), _sample_prepared(), cfg, transport, batch_size=2)
    assert len(seen) == 3 and len(rep.errors) == 1
    assert rep.repaired == ["V0", "V1", "V4"] and rep.unresolved == ["V2", "V3"]
    assert missing_symbols(merged) == ["V2", "V3"]
