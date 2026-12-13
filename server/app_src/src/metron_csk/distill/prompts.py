"""Versioned distillation prompt builder (design §18.5)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from metron_csk.distill.prepare import PreparedDocument

TEMPLATE_VERSION = "v1"
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts" / TEMPLATE_VERSION

MODULE_DESCRIPTIONS: dict[str, str] = {
    "A": (
        "Document identity, contribution types, problem, hypothesis, scope_in/out, "
        "and experimental setup."
    ),
    "B": "Domain terms, symbol definitions (with units and row/column convention), and LaTeX equations.",
    "C": (
        "Author procedures, explicit parameters with units/ranges, normative requirements "
        "(shall/should/may), and acceptance criteria."
    ),
    "D": (
        "Quantitative results (with mandatory evaluation_protocol), comparisons, "
        "and internal inconsistencies."
    ),
    "E": (
        "Mathematical/physical/experimental assumptions, invariances, author-declared "
        "limitations, and atomic claims."
    ),
}

MODULE_CHECKLISTS: dict[str, str] = {
    "A": (
        "- Problem statement and central hypothesis (or null)\n"
        "- Explicit scope_in and scope_out\n"
        "- Every device, target chart, illuminant, measurement instrument, dataset split, "
        "and software library"
    ),
    "B": (
        "- All defined domain terms with definition quotes\n"
        "- All symbols with meaning, dimension, unit, and vector/matrix orientation\n"
        "- All numbered equations and key unnumbered model/loss/metric equations"
    ),
    "C": (
        "- Step-by-step author procedures (not Metron platform procedures)\n"
        "- Every explicit parameter value, unit, range, and applies_when conditions\n"
        "- Every normative requirement (shall/should/may/shall_not) and numeric acceptance criterion"
    ),
    "D": (
        "- Every relevant table row and numeric benchmark result with evaluation_protocol\n"
        "- Every method comparison and statistical significance\n"
        "- Any internal contradiction between text and tables"
    ),
    "E": (
        "- Explicit mathematical, physical, experimental, and statistical assumptions\n"
        "- Declared invariances (exposure scale, white point, illuminant, patch permutation)\n"
        "- Author-declared limitations and failure modes\n"
        "- Atomic falsifiable claims derived exclusively from Modules A-D"
    ),
}


def load_prompt_template(filename: str) -> str:
    """Read a versioned prompt template file."""
    return (PROMPTS_DIR / filename).read_text(encoding="utf-8")


def build_p1_messages(
    prepared: PreparedDocument,
    module: str,
    *,
    kind_hint: str = "journal_article",
    year: int | str = "unknown",
    original_language: str = "en",
    prior_modules: Mapping[str, Any] | None = None,
    retry_feedback: Sequence[str] = (),
    enable_prompt_cache: bool = False,
) -> list[dict[str, Any]]:
    """Build system + user messages for Pass 1 module extraction."""
    mod = module.upper()
    if mod not in MODULE_DESCRIPTIONS:
        raise ValueError(f"Unsupported P1 module {module!r}")

    system_text = load_prompt_template("system_p1.txt")
    extra_parts: list[str] = []
    if mod == "E" and prior_modules:
        extra_parts.append(
            "EXTRACTED MODULES A-D (derive Module E claims strictly from these verified items):\n"
            + json.dumps(prior_modules, ensure_ascii=False)
        )
    if retry_feedback:
        extra_parts.append(
            "GATE 1 RETRY FEEDBACK (fix ONLY these failures):\n- " + "\n- ".join(retry_feedback)
        )
    extra_context = ("\n" + "\n\n".join(extra_parts) + "\n") if extra_parts else ""

    paginated_text = prepared.to_paginated_text()
    user_tmpl = load_prompt_template("module_user.txt")
    rendered_user = user_tmpl.format(
        paginated_text=paginated_text,
        source_id=prepared.source_id,
        kind_hint=kind_hint,
        year=year,
        original_language=original_language,
        page_mapping=json.dumps(prepared.page_map),
        module_name=mod,
        module_description=MODULE_DESCRIPTIONS[mod],
        module_checklist=MODULE_CHECKLISTS[mod],
        extra_context=extra_context,
    )

    if enable_prompt_cache:
        # Split into cacheable source prefix + dynamic module suffix
        marker = "\n\nDOCUMENT METADATA"
        prefix, suffix = rendered_user.split(marker, 1)
        user_content: Any = [
            {"type": "text", "text": prefix, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": marker + suffix},
        ]
    else:
        user_content = rendered_user

    return [
        {"role": "system", "content": system_text},
        {"role": "user", "content": user_content},
    ]


def build_p2_messages(prepared: PreparedDocument, dr_ab_to_e: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Build Pass 2 independent auditor messages."""
    tmpl = load_prompt_template("audit_p2.txt")
    content = tmpl.format(
        paginated_text=prepared.to_paginated_text(),
        dr_json=json.dumps(dr_ab_to_e, ensure_ascii=False, indent=2),
    )
    return [{"role": "user", "content": content}]


def build_p2b_messages(
    prepared: PreparedDocument, disputed_items: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Build Pass 2b frontier arbitrator messages."""
    tmpl = load_prompt_template("arbitrate_p2b.txt")
    content = tmpl.format(
        paginated_text=prepared.to_paginated_text(),
        disputed_json=json.dumps(list(disputed_items), ensure_ascii=False, indent=2),
    )
    return [{"role": "user", "content": content}]


def build_p3_messages(
    verified_dr: Mapping[str, Any], closed_vocabulary: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Build Pass 3 operational synthesis messages (Module F, no source PDF)."""
    tmpl = load_prompt_template("synthesis_p3.txt")
    content = tmpl.format(
        vocabulary_json=json.dumps(list(closed_vocabulary), ensure_ascii=False, indent=2),
        dr_json=json.dumps(verified_dr, ensure_ascii=False, indent=2),
    )
    return [{"role": "user", "content": content}]
