from __future__ import annotations

import pytest

from metron_csk.distill.ingest import ClaimIdRegistry
from metron_csk.distill.publishable import build_bundle, filter_record


def _dr() -> dict:
    return {
        "module_a": {"problem": {"statement": "p", "evidence": [1]}, "hypothesis": {"statement": "h"}},
        "module_c": {
            "procedures": [
                {"name": "p0", "steps": [{"action": "s0"}, {"action": "s1"}, {"action": "s2"}]},
                {"name": "p1", "steps": [{"action": "t0"}]},
            ]
        },
    }


REFS = [
    "module_a.problem",
    "module_a.hypothesis",
    "module_c.procedures[0]",
    "module_c.procedures[0].steps[0]",
    "module_c.procedures[0].steps[1]",
    "module_c.procedures[0].steps[2]",
    "module_c.procedures[1]",
    "module_c.procedures[1].steps[0]",
]


def test_everything_accepted_leaves_the_record_unchanged() -> None:
    assert filter_record(_dr(), set(REFS), REFS) == _dr()


def test_rejected_list_items_are_removed_without_shifting_the_survivors() -> None:
    keep = set(REFS) - {"module_c.procedures[0].steps[0]", "module_c.procedures[0].steps[2]"}
    out = filter_record(_dr(), keep, REFS)
    assert out["module_c"]["procedures"][0]["steps"] == [{"action": "s1"}]


def test_rejecting_a_parent_drops_its_children() -> None:
    keep = set(REFS) - {"module_c.procedures[0]", "module_c.procedures[0].steps[1]"}
    out = filter_record(_dr(), keep, REFS)
    assert [p["name"] for p in out["module_c"]["procedures"]] == ["p1"]


def test_rejected_singletons_are_withheld_and_the_input_is_not_mutated() -> None:
    dr = _dr()
    out = filter_record(dr, set(REFS) - {"module_a.problem", "module_a.hypothesis"}, REFS)
    assert out["module_a"]["problem"]["evidence"] == []
    assert out["module_a"]["hypothesis"] is None
    assert dr == _dr()


def test_production_is_refused(tmp_path) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValueError, match="production"):
        build_bundle({}, tmp_path, ClaimIdRegistry(), [], release_id="x", channel="production")
