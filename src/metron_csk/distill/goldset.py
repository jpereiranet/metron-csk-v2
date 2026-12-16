"""Stratified gold set for measuring the per-item auditor against human labels (pure, no I/O).

Accepted items (audit verdict ``supported``) are stratified by module; ``discrepancy`` and ``rejected``
items form one stratum each. Estimates weight every stratum by its population, so oversampling the
small strata does not bias precision or recall.
"""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

DEFAULT_QUOTAS: dict[str, int] = {
    **{f"supported:{m}": 24 for m in "ABCDE"},
    "discrepancy": 40,
    "rejected": 20,
}
LABELS = ("correct", "incorrect", "unsure")


def stratum_of(record: Mapping[str, Any]) -> str | None:
    """Stratum of an ``items.json`` record, or None if the auditor never judged the item."""
    if record["g1"] == "fail" or not record["deps_ok"]:
        return None
    g2 = record["g2"]
    if g2 == "supported":
        return f"supported:{record['module']}"
    if g2 in ("discrepancy", "rejected"):
        return str(g2)
    return None


def draw_sample(
    population: Sequence[Mapping[str, Any]], quotas: Mapping[str, int], seed: int
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Return (sampled records with ``stratum``, population size per stratum). Deterministic."""
    strata: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for rec in population:
        s = stratum_of(rec)
        if s is not None:
            strata[s].append(rec)
    rng = random.Random(seed)
    sample: list[dict[str, Any]] = []
    for name in sorted(strata):
        pool = sorted(strata[name], key=lambda r: (r["source_id"], r["item_key"]))
        n = min(quotas.get(name, 0), len(pool))
        sample.extend({**r, "stratum": name} for r in rng.sample(pool, n))
    rng.shuffle(sample)  # review order must not reveal the stratum
    return sample, {k: len(v) for k, v in sorted(strata.items())}


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    den = 1 + z * z / n
    mid = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (mid - half) / den), min(1.0, (mid + half) / den))


def score(
    sample: Sequence[Mapping[str, Any]],
    population_sizes: Mapping[str, int],
    labels: Mapping[str, str],
    *,
    unsure_as: str | None = None,
) -> dict[str, Any]:
    """Population-weighted precision and recall of ``supported`` against human labels.

    ``labels`` maps ``gold_id`` to a label. Unsure labels are left out unless ``unsure_as`` is given.
    A metric is None while a stratum it needs has no usable labels.
    """
    ok: Counter[str] = Counter()
    n: Counter[str] = Counter()
    for row in sample:
        label = labels.get(row["gold_id"])
        if label is None:
            continue
        if label not in LABELS:
            raise ValueError(f"unknown label {label!r} for {row['gold_id']}")
        if label == "unsure":
            if unsure_as is None:
                continue
            label = unsure_as
        n[row["stratum"]] += 1
        ok[row["stratum"]] += label == "correct"

    accepted = [s for s in population_sizes if s.startswith("supported:")]

    def estimated_correct(strata: Sequence[str]) -> float | None:
        if not strata or any(n[s] == 0 for s in strata):
            return None
        return sum(population_sizes[s] * ok[s] / n[s] for s in strata)

    tp = estimated_correct(accepted)
    all_correct = estimated_correct(list(population_sizes))
    accepted_total = sum(population_sizes[s] for s in accepted)
    return {
        "labelled": sum(n.values()),
        "precision": tp / accepted_total if tp is not None and accepted_total else None,
        "recall": tp / all_correct if tp is not None and all_correct else None,
        "strata": {
            s: {
                "population": size,
                "labelled": n[s],
                "correct": ok[s],
                "ci95": [round(x, 3) for x in wilson_interval(ok[s], n[s])],
            }
            for s, size in population_sizes.items()
        },
    }
