from __future__ import annotations

from typing import Any

import pytest

from metron_csk.distill.goldset import draw_sample, score, stratum_of, wilson_interval


def _rec(i: int, g2: str, module: str = "B", g1: str = "pass", deps: bool = True) -> dict[str, Any]:
    return {
        "source_id": "SRC-000001",
        "item_key": f"k{i}",
        "module": module,
        "g1": g1,
        "g2": g2,
        "deps_ok": deps,
    }


def test_only_judged_items_belong_to_a_stratum() -> None:
    assert stratum_of(_rec(1, "supported", "C")) == "supported:C"
    assert stratum_of(_rec(1, "rejected")) == "rejected"
    assert stratum_of(_rec(1, "unaudited")) is None
    assert stratum_of(_rec(1, "supported", g1="fail")) is None
    assert stratum_of(_rec(1, "supported", deps=False)) is None


def test_sample_is_deterministic_and_respects_quotas() -> None:
    pop = [_rec(i, "supported") for i in range(50)] + [_rec(i + 100, "discrepancy") for i in range(5)]
    quotas = {"supported:B": 10, "discrepancy": 40}
    first, sizes = draw_sample(pop, quotas, seed=7)
    again, _ = draw_sample(list(reversed(pop)), quotas, seed=7)
    assert first == again
    assert sizes == {"discrepancy": 5, "supported:B": 50}
    assert sum(r["stratum"] == "supported:B" for r in first) == 10
    assert sum(r["stratum"] == "discrepancy" for r in first) == 5


def test_precision_and_recall_are_weighted_by_population() -> None:
    sample = [{"gold_id": f"s{i}", "stratum": "supported:B"} for i in range(10)]
    sample += [{"gold_id": f"d{i}", "stratum": "discrepancy"} for i in range(10)]
    labels = {f"s{i}": "correct" if i < 9 else "incorrect" for i in range(10)}
    labels |= {f"d{i}": "correct" if i < 5 else "incorrect" for i in range(10)}
    out = score(sample, {"supported:B": 900, "discrepancy": 100}, labels)
    assert out["precision"] == pytest.approx(0.9)
    assert out["recall"] == pytest.approx(810 / 860)


def test_metrics_are_withheld_until_every_needed_stratum_is_labelled() -> None:
    sample = [{"gold_id": "s", "stratum": "supported:B"}, {"gold_id": "d", "stratum": "discrepancy"}]
    out = score(sample, {"supported:B": 10, "discrepancy": 10}, {"s": "correct"})
    assert out["precision"] == 1.0
    assert out["recall"] is None


def test_unsure_is_excluded_by_default_and_can_count_as_incorrect() -> None:
    sample = [{"gold_id": "a", "stratum": "supported:B"}, {"gold_id": "b", "stratum": "supported:B"}]
    labels = {"a": "correct", "b": "unsure"}
    sizes = {"supported:B": 10}
    assert score(sample, sizes, labels)["precision"] == 1.0
    assert score(sample, sizes, labels, unsure_as="incorrect")["precision"] == 0.5


def test_unknown_label_is_an_error() -> None:
    with pytest.raises(ValueError):
        score([{"gold_id": "a", "stratum": "rejected"}], {"rejected": 1}, {"a": "maybe"})


def test_wilson_interval_stays_inside_the_unit_interval() -> None:
    lo, hi = wilson_interval(24, 24)
    assert 0.8 < lo < 1.0 and hi == pytest.approx(1.0)
    assert wilson_interval(0, 0) == (0.0, 1.0)
