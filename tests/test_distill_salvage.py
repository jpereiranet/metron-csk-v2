"""Regression: one malformed item used to make a whole extracted source ``schema_invalid``."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from metron_csk.distill.salvage import salvage_record

SAMPLE = Path(__file__).resolve().parents[1] / "staging/distill_v2/SRC-000005/dr.json"


@pytest.fixture
def valid() -> dict[str, Any]:
    if not SAMPLE.exists():
        pytest.skip("distilled staging output not available")
    record, _ = salvage_record(json.loads(SAMPLE.read_text(encoding="utf-8")))
    assert record is not None
    return record


def test_valid_record_is_untouched(valid: dict[str, Any]) -> None:
    assert salvage_record(valid) == (valid, 0)


def test_free_form_claim_keys_are_renumbered(valid: dict[str, Any]) -> None:
    broken = copy.deepcopy(valid)
    broken["module_e"]["claims"][0]["claim_key"] = "smoothness_threshold"
    out, pruned = salvage_record(broken)
    assert out is not None and pruned == 0
    assert out["module_e"]["claims"][0]["claim_key"] == "C-001"
    assert len(out["module_e"]["claims"]) == len(valid["module_e"]["claims"])


def test_only_the_offending_evidence_or_item_is_pruned(valid: dict[str, Any]) -> None:
    broken = copy.deepcopy(valid)
    claim = broken["module_e"]["claims"][0]
    bad = copy.deepcopy(claim["evidence"][0])
    bad["quote"] = "..."
    claim["evidence"].append(bad)
    out, pruned = salvage_record(broken)
    assert out == valid and pruned == 1


def test_errors_outside_list_items_are_not_salvageable(valid: dict[str, Any]) -> None:
    broken = copy.deepcopy(valid)
    del broken["module_c"]
    assert salvage_record(broken)[0] is None
