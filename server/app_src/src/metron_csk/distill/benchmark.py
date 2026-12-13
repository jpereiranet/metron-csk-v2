"""Comparative model benchmarking metrics and selection decision rule (design §18.9.4)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ModelBenchmarkScore:
    """Aggregated §18.9.4 metrics for one candidate model configuration."""

    model_id: str
    family: str
    recall: float
    precision_supported: float
    verbatim_quote_rate: float
    numeric_fidelity: float
    locator_accuracy: float
    equation_equivalence: float
    first_attempt_schema_validity: float
    hallucination_rate: float
    auditor_error_detection: float | None
    mean_cost_usd: float
    mean_latency_s: float

    def passes_extractor_thresholds(self) -> bool:
        """Apply §18.9.4 acceptance thresholds for an extraction model."""
        return (
            self.recall >= 0.90
            and self.precision_supported >= 0.97
            and self.verbatim_quote_rate >= 0.99
            and self.numeric_fidelity >= 1.00
            and self.locator_accuracy >= 0.97
            and self.equation_equivalence >= 0.95
            and self.first_attempt_schema_validity >= 0.95
            and self.hallucination_rate <= 0.01
        )


def compute_extractor_score(
    model_id: str,
    gold_items: Sequence[Mapping[str, Any]],
    extracted_items: Sequence[Mapping[str, Any]],
    *,
    matched_gold_keys: set[str],
    supported_count: int,
    verbatim_valid_count: int,
    numeric_total: int,
    numeric_exact_count: int,
    locator_correct_count: int,
    equation_total: int,
    equation_equiv_count: int,
    schema_attempts_total: int,
    schema_first_try_ok: int,
    unsupported_after_gate1: int,
    total_cost_usd: float,
    total_latency_s: float,
    doc_count: int,
) -> ModelBenchmarkScore:
    """Compute exact §18.9.4 benchmark scorecard from measured pilot-set results."""
    n_gold = max(1, len(gold_items))
    n_ext = max(1, len(extracted_items))
    n_docs = max(1, doc_count)
    return ModelBenchmarkScore(
        model_id=model_id,
        family=model_id.split("/", 1)[0].casefold(),
        recall=len(matched_gold_keys) / n_gold,
        precision_supported=supported_count / n_ext,
        verbatim_quote_rate=verbatim_valid_count / n_ext,
        numeric_fidelity=(numeric_exact_count / numeric_total) if numeric_total else 1.0,
        locator_accuracy=locator_correct_count / n_ext,
        equation_equivalence=(equation_equiv_count / equation_total) if equation_total else 1.0,
        first_attempt_schema_validity=(
            schema_first_try_ok / schema_attempts_total if schema_attempts_total else 1.0
        ),
        hallucination_rate=unsupported_after_gate1 / n_ext,
        auditor_error_detection=None,
        mean_cost_usd=total_cost_usd / n_docs,
        mean_latency_s=total_latency_s / n_docs,
    )


def select_winning_extractor(candidates: Sequence[ModelBenchmarkScore]) -> ModelBenchmarkScore:
    """Choose extractor with highest recall meeting thresholds, breaking ties by lowest cost."""
    passing = [c for c in candidates if c.passes_extractor_thresholds()]
    if not passing:
        raise ValueError("No candidate extractor meets the §18.9.4 acceptance thresholds")
    return sorted(
        passing,
        key=lambda c: (-round(c.recall, 6), round(c.mean_cost_usd, 6), c.mean_latency_s),
    )[0]


def select_winning_auditor(
    candidates: Sequence[ModelBenchmarkScore],
    *,
    extractor_family: str,
    min_error_detection: float = 0.90,
) -> ModelBenchmarkScore:
    """Choose highest error-detection auditor from a different family than the extractor."""
    eligible = [
        c
        for c in candidates
        if c.family != extractor_family.casefold()
        and c.auditor_error_detection is not None
        and c.auditor_error_detection >= min_error_detection
    ]
    if not eligible:
        raise ValueError(
            f"No auditor from a family different from '{extractor_family}' met "
            f"error detection >= {min_error_detection}"
        )
    return sorted(
        eligible,
        key=lambda c: (
            -round(float(c.auditor_error_detection or 0.0), 6),
            round(c.mean_cost_usd, 6),
        ),
    )[0]
