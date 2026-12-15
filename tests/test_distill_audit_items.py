"""Full per-item audit (design F2) with an injected fake auditor; no network."""

from __future__ import annotations

import json
from typing import Any

from metron_csk.distill.audit_items import audit_items, build_item_audit_messages, select_items_to_audit
from metron_csk.distill.items import evaluate_items
from metron_csk.distill.openrouter import DistillationConfig
from tests.test_distill import _sample_prepared, _valid_dr

CFG = DistillationConfig(extractor_model="google/gemini-test", auditor_model="anthropic/claude-test")


def _keys_in(payload: Any) -> list[str]:
    text = payload["messages"][0]["content"][1]["text"]
    items = json.loads(text.split("\n", 2)[-1].split("\n")[0]) if text.startswith("BATCH") else None
    if items is None:
        start = text.index("[{")
        items = json.loads(text[start : text.rindex("}]") + 2])
    return [i["item_key"] for i in items]


def _resp(verdicts: list[tuple[str, str]], cost: float = 0.01) -> dict[str, Any]:
    body = {
        "verdicts": [
            {"item_key": k, "verdict": v, "reason": "checked", "checked_page": 1} for k, v in verdicts
        ]
    }
    return {"choices": [{"message": {"content": json.dumps(body)}}], "usage": {"cost": cost}}


def test_every_item_gets_a_verdict_and_prefix_is_cacheable() -> None:
    dr = _valid_dr()
    records, _ = evaluate_items(dr, [])
    calls: list[Any] = []

    def transport(payload: Any) -> dict[str, Any]:
        calls.append(payload)
        return _resp([(k, "supported") for k in _keys_in(payload)])

    res = audit_items(dr, records, _sample_prepared(), CFG, transport, batch_size=3)
    assert res.missing == [] and res.audited == len(records)
    assert len(calls) >= 2  # several modules / batches
    first = calls[0]["messages"][0]["content"]
    assert first[0]["cache_control"] == {"type": "ephemeral"}
    assert "item_key" in first[1]["text"]


def test_skipped_keys_are_re_asked_once_then_left_unaudited() -> None:
    dr = _valid_dr()
    records, _ = evaluate_items(dr, [])
    skip = {records[0].item_key}
    asks_for_skipped: list[int] = []

    def transport(payload: Any) -> dict[str, Any]:
        keys = _keys_in(payload)
        if records[0].item_key in keys:
            asks_for_skipped.append(len(keys))
        return _resp([(k, "supported") for k in keys if k not in skip])

    res = audit_items(dr, records, _sample_prepared(), CFG, transport, batch_size=50)
    assert res.missing == [records[0].item_key]
    assert len(asks_for_skipped) == 2  # original ask + exactly one retry
    assert asks_for_skipped[1] == 1  # the retry asks only for the skipped key


def test_failed_gate1_items_are_not_audited_and_unknown_keys_ignored() -> None:
    dr = _valid_dr()
    records, _ = evaluate_items(dr, [])
    records[0].g1 = "fail"
    selected = {k for v in select_items_to_audit(dr, records).values() for k, _ in v}
    assert records[0].item_key not in selected

    def transport(payload: Any) -> dict[str, Any]:
        return _resp([(k, "supported") for k in _keys_in(payload)] + [("ghost:1", "supported")])

    res = audit_items(dr, records, _sample_prepared(), CFG, transport)
    assert "ghost:1" in res.unknown_keys and "ghost:1" not in res.verdicts


def test_keyed_verdicts_drive_g2_status() -> None:
    dr = _valid_dr()
    base, _ = evaluate_items(dr, [])
    verdicts = {r.item_key: {"verdict": "supported"} for r in base}
    verdicts[base[0].item_key] = {"verdict": "wrong_value"}
    verdicts[base[1].item_key] = {"verdict": "partially_supported"}
    del verdicts[base[2].item_key]
    recs, _ = evaluate_items(dr, [], keyed_verdicts=verdicts)
    assert [r.g2 for r in recs[:3]] == ["rejected", "discrepancy", "unaudited"]
    assert all(r.g2 == "supported" for r in recs[3:] if r.deps_ok)


def test_message_builder_puts_source_text_before_items() -> None:
    msgs = build_item_audit_messages(_sample_prepared(), "E", [("E.claims:C-1", {"statement": "x"})])
    parts = msgs[0]["content"]
    assert "PDF p.1" in parts[0]["text"] and "E.claims:C-1" in parts[1]["text"]
