"""Tests for M4 distillation pipeline: P0, Gates 1-2, OpenRouter client, render, and benchmarks."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from metron_csk.distill import (
    REQUIRED_L4_ANCHORS,
    DistillationConfig,
    ModelBenchmarkScore,
    PreparedDocument,
    PreparedPage,
    check_latex_syntax,
    check_openrouter_catalog,
    chunk_pages_by_budget,
    compute_extractor_score,
    distill_document,
    gate0_check_preparation,
    is_alias_model,
    is_valid_unit,
    prepare_pdf,
    render_claim_rows,
    render_glossary_candidates,
    render_l4_markdown,
    run_gate1,
    run_gate2,
    select_winning_auditor,
    select_winning_extractor,
    verify_pdf_doi,
    verify_quote_on_page,
)


def _make_sample_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text(
        (50, 60),
        "1 Introduction\n"
        "DOI: 10.1000/metron.2026.001\n"
        "Linear camera characterization maps sensor RGB to CIE XYZ.\n"
        "The degree of linear polarization DoLP must not exceed 1.0 under physical light.\n"
        "XYZ = RGB * M (1)\n"
        "1461",
    )
    p2 = doc.new_page()
    p2.insert_text(
        (50, 60),
        "2 Results\n"
        "Cross-validation mean CIEDE2000 was 1.24 dE00 across 24 patches.\n"
        "Polynomial overfitting degrades extrapolation outside the target gamut.\n"
        "1462",
    )
    for idx in range(3, 8):
        px = doc.new_page()
        if idx == 6:
            px.insert_text((50, 60), "References\n[1] Hong et al. 2001.\n1466")
        else:
            px.insert_text((50, 60), f"Section {idx} details and analysis text.\n{1460 + idx}")
    doc.save(path)
    doc.close()
    return path


def _sample_prepared() -> PreparedDocument:
    p1 = PreparedPage(
        pdf_page=1,
        printed_page="1461",
        text=(
            "1 Introduction\n"
            "Linear camera characterization maps sensor RGB to CIE XYZ.\n"
            "The degree of linear polarization DoLP must not exceed 1.0 under physical light.\n"
            "XYZ = RGB * M (1)\n"
        ),
        char_count=180,
        tables=(),
        equations=({"eq_number": "1", "pdf_page": 1, "raw_text": "XYZ = RGB * M"},),
        needs_image=True,
    )
    p2 = PreparedPage(
        pdf_page=2,
        printed_page="1462",
        text=(
            "2 Results\n"
            "Cross-validation mean CIEDE2000 was 1.24 dE00 across 24 patches.\n"
            "Polynomial overfitting degrades extrapolation outside the target gamut.\n"
        ),
        char_count=160,
        tables=(),
        equations=(),
        needs_image=False,
    )
    return PreparedDocument(
        source_id="SRC-000001",
        input_sha256="a" * 64,
        page_count=2,
        pages=(p1, p2),
        page_map={1: "1461", 2: "1462"},
        sections=({"pdf_page": 1, "printed_page": "1461", "heading": "1 Introduction"},),
        key_image_pages=(1,),
    )


def _valid_dr() -> dict[str, Any]:
    ev1 = {
        "page_printed": "1461",
        "page_pdf": 1,
        "locator": "§1",
        "quote": "Linear camera characterization maps sensor RGB to CIE XYZ.",
        "quote_kind": "text",
    }
    ev_dolp = {
        "page_printed": "1461",
        "page_pdf": 1,
        "locator": "§1",
        "quote": "The degree of linear polarization DoLP must not exceed 1.0 under physical light.",
        "quote_kind": "text",
    }
    ev_eq = {
        "page_printed": "1461",
        "page_pdf": 1,
        "locator": "Eq. (1)",
        "quote": "XYZ = RGB * M (1)",
        "quote_kind": "equation",
    }
    ev_res = {
        "page_printed": "1462",
        "page_pdf": 2,
        "locator": "§2",
        "quote": "Cross-validation mean CIEDE2000 was 1.24 dE00 across 24 patches.",
        "quote_kind": "text",
    }
    ev_lim = {
        "page_printed": "1462",
        "page_pdf": 2,
        "locator": "§2",
        "quote": "Polynomial overfitting degrades extrapolation outside the target gamut.",
        "quote_kind": "text",
    }
    return {
        "schema_version": "1.0",
        "source_id": "SRC-000001",
        "module_a": {
            "document_kind": "journal_article",
            "contribution_type": ["method"],
            "problem": {"statement": "Map camera RGB responses to CIE XYZ.", "evidence": [ev1]},
            "hypothesis": None,
            "scope_in": ["linear RAW captures"],
            "scope_out": [],
            "setup": {
                "devices": [],
                "targets": [],
                "illumination": [],
                "measurement": [],
                "datasets": [],
                "software": [],
            },
        },
        "module_b": {
            "terms": [
                {
                    "term": "camera characterization",
                    "definition_quote": "Linear camera characterization maps sensor RGB to CIE XYZ.",
                    "scope": None,
                    "evidence": [ev1],
                }
            ],
            "symbols": [
                {
                    "symbol": "M",
                    "meaning": "3x3 linear color correction matrix",
                    "dimension": "3x3",
                    "unit": "ratio",
                    "convention": "row_vector",
                    "evidence": [ev_eq],
                }
            ],
            "equations": [
                {
                    "id": "(1)",
                    "latex": r"\mathbf{XYZ} = \mathbf{RGB}\,\mathbf{M}",
                    "role": "model",
                    "variables": ["M"],
                    "dimensions": "N x 3",
                    "assumptions": ["linear sensor response"],
                    "convention": "row_vector",
                    "transcription": "from_text",
                    "evidence": [ev_eq],
                }
            ],
        },
        "module_c": {
            "procedures": [],
            "parameters": [
                {
                    "name": "dolp_upper_bound",
                    "value": 1.0,
                    "unit": "ratio",
                    "range": "[0, 1.0]",
                    "kind": "required",
                    "applies_when": [],
                    "rationale_quote": None,
                    "evidence": [ev_dolp],
                }
            ],
            "normative_requirements": [],
            "acceptance_criteria": [],
        },
        "module_d": {
            "results": [
                {
                    "metric": "CIEDE2000_mean",
                    "value": 1.24,
                    "unit": "dE00",
                    "condition": "24 patches",
                    "dataset_ref": None,
                    "baseline": None,
                    "uncertainty": None,
                    "n": 24,
                    "evaluation_protocol": "cross_validation",
                    "evidence": [ev_res],
                }
            ],
            "comparisons": [],
            "internal_inconsistencies": [],
        },
        "module_e": {
            "assumptions": [],
            "invariances": [],
            "limitations": [
                {
                    "condition": "high-order polynomial extrapolation",
                    "effect": "error increases outside target gamut",
                    "detection_signal": None,
                    "mitigation": None,
                    "origin": "stated_by_authors",
                    "evidence": [ev_lim],
                }
            ],
            "claims": [
                {
                    "claim_key": "C-001",
                    "claim_type": "threshold",
                    "statement": "Under physical illumination, DoLP must not exceed 1.0.",
                    "conditions": [{"variable": "dolp", "operator": "<=", "value": 1.0, "free_text": None}],
                    "payload": {"value": 1.0, "unit": "ratio", "comparator": "<="},
                    "evidence_strength": "derivation",
                    "origin": "stated_by_authors",
                    "confidence": "explicit",
                    "evidence": [ev_dolp],
                    "operationalizable": True,
                    "predicate_sketch": "dolp_max <= 1.0",
                }
            ],
        },
    }


def test_prepare_pdf_and_gate0(tmp_path: Path) -> None:
    pdf_file = _make_sample_pdf(tmp_path / "sample.pdf")
    render_dir = tmp_path / "rendered"
    prep = prepare_pdf(
        pdf_file,
        "SRC-000001",
        expected_doi="10.1000/metron.2026.001",
        trim_references=True,
        render_dir=render_dir,
    )
    assert prep.page_count == 6
    assert prep.trimmed_reference_from_page == 6
    assert prep.page_map[1] == "1461"
    assert len(prep.sections) >= 2
    assert len(prep.pages[0].equations) == 1
    assert gate0_check_preparation(prep).passed is True
    assert list(render_dir.glob("*.png"))

    with pytest.raises(ValueError, match="conflicts with source DOI"):
        verify_pdf_doi(prep.pages, "10.9999/wrong")

    windows = chunk_pages_by_budget(prep.pages, max_chars=250, overlap_pages=1)
    assert len(windows) >= 2


def test_gate1_passes_valid_dr_and_rejects_hallucinations() -> None:
    prep = _sample_prepared()
    dr = _valid_dr()
    rep = run_gate1(dr, prep)
    assert rep.passed is True
    assert rep.quote_pass_rate == 1.0

    # Ligature & hyphenation normalization
    ok, sim = verify_quote_on_page(
        "characterization maps sensor RGB",
        "charac-\nterization maps sensor RGB ﬁnally",
    )
    assert ok and sim >= 0.97
    assert is_valid_unit("dE00") is True
    assert is_valid_unit("nonsense_unit_xyz") is False
    assert check_latex_syntax(r"\mathbf{X} = {a + b") != []

    # Hallucinated quote fails Gate 1
    bad_q = deepcopy(dr)
    bad_q["module_e"]["claims"][0]["evidence"][0]["quote"] = "This fabricated sentence is nowhere in PDF."
    r_bad_q = run_gate1(bad_q, prep)
    assert r_bad_q.passed is False
    assert "E" in r_bad_q.failed_modules
    assert any(i.code == "quote_not_verbatim" for i in r_bad_q.issues)

    # Unverified number fails Gate 1
    bad_num = deepcopy(dr)
    bad_num["module_d"]["results"][0]["value"] = 99.99
    r_bad_num = run_gate1(bad_num, prep)
    assert r_bad_num.passed is False
    assert "D" in r_bad_num.failed_modules
    assert any(i.code == "unverified_number" for i in r_bad_num.issues)

    # First-person prose & platform leak fail Gate 1
    bad_prose = deepcopy(dr)
    bad_prose["module_e"]["claims"][0]["statement"] = "We enforce CAP-000001 in Metron."
    r_bad_prose = run_gate1(bad_prose, prep)
    assert r_bad_prose.passed is False
    assert any(i.code == "first_person_prohibited" for i in r_bad_prose.issues)
    assert any(i.code == "platform_leak_prohibited" for i in r_bad_prose.issues)


def test_gate2_reconciliation_arbitration_and_low_confidence() -> None:
    audit = {
        "item_verdicts": [
            {"item_ref": "module_e.claims[0]", "verdict": "supported", "reason": "ok", "checked_page": 1},
            {
                "item_ref": "module_d.results[0]",
                "verdict": "missing_condition",
                "reason": "check",
                "checked_page": 2,
            },
        ],
        "omissions": [],
        "equation_audit": [],
        "global_flags": [],
    }
    g2_wait = run_gate2(audit)
    assert g2_wait.passed is False
    assert g2_wait.arbitration_needed_refs == ("module_d.results[0]",)

    arb = {
        "resolutions": [
            {
                "item_ref": "module_d.results[0]",
                "confirmed": True,
                "resolution": "keep",
                "notes": "Confirmed on p. 1462",
                "checked_page": 2,
            }
        ]
    }
    g2_ok = run_gate2(audit, arbitrator_verdict=arb)
    assert g2_ok.passed is True
    assert g2_ok.disputed_refs == ()

    # >10% discard rate marks low_confidence
    bad_audit = {
        "item_verdicts": [
            {"item_ref": "i1", "verdict": "supported", "reason": "ok", "checked_page": 1},
            {"item_ref": "i2", "verdict": "unsupported", "reason": "hallucinated", "checked_page": 1},
        ],
        "omissions": [
            {
                "module": "B",
                "description": "Missing Eq 2",
                "page_pdf": 1,
                "quote": "Eq 2 text",
                "severity": "critical",
            }
        ],
        "equation_audit": [],
        "global_flags": [],
    }
    g2_low = run_gate2(bad_audit)
    assert g2_low.passed is False
    assert g2_low.low_confidence is True
    assert g2_low.omission_retry_needed is True


def test_openrouter_config_catalog_retry_cache_and_render(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="different model families"):
        DistillationConfig(
            extractor_model="anthropic/claude-sonnet-5.5",
            auditor_model="anthropic/claude-opus-5.5",
        )
    with pytest.raises(ValueError, match="alias"):
        DistillationConfig(extractor_model="~anthropic/claude-latest", auditor_model="openai/gpt-6.2-sol")
    assert is_alias_model("~vendor/x") is True

    cfg = DistillationConfig(
        extractor_model="anthropic/claude-sonnet-5.5",
        auditor_model="openai/gpt-6.2-sol",
        arbitrator_model="anthropic/claude-opus-5.5",
        restricted_license=True,
        max_retries=2,
    )
    catalog_payload = {
        "data": [
            {
                "id": "anthropic/claude-sonnet-5.5",
                "context_length": 1_000_000,
                "supported_parameters": ["structured_outputs", "reasoning"],
                "pricing": {"prompt": "0.000002", "completion": "0.000010"},
            },
            {
                "id": "openai/gpt-6.2-sol",
                "context_length": 1_050_000,
                "supported_parameters": ["structured_outputs", "reasoning"],
                "pricing": {"prompt": "0.000002", "completion": "0.000010"},
            },
            {
                "id": "anthropic/claude-opus-5.5",
                "context_length": 1_000_000,
                "supported_parameters": ["structured_outputs", "reasoning"],
                "pricing": {"prompt": "0.000004", "completion": "0.000020"},
            },
        ]
    }
    caps = check_openrouter_catalog(cfg, catalog_payload=catalog_payload)
    assert caps["anthropic/claude-sonnet-5.5"].supports_temperature is False

    prep = _sample_prepared()
    dr = _valid_dr()
    calls: list[dict[str, Any]] = []
    d_attempts = {"n": 0}

    def fake_transport(payload: dict[str, Any]) -> dict[str, Any]:
        calls.append(dict(payload))
        assert payload["provider"]["require_parameters"] is True
        assert payload["provider"]["data_collection"] == "deny"
        assert "temperature" not in payload  # Not declared by model in catalog!
        schema_name = payload["response_format"]["json_schema"]["name"]
        if schema_name == "dr_module_a":
            out = dr["module_a"]
        elif schema_name == "dr_module_b":
            out = dr["module_b"]
        elif schema_name == "dr_module_c":
            out = dr["module_c"]
        elif schema_name == "dr_module_d":
            d_attempts["n"] += 1
            bad_d = deepcopy(dr["module_d"])
            if d_attempts["n"] == 1:
                bad_d["results"][0]["value"] = 88.88  # Trigger Gate 1 targeted retry!
            out = bad_d
        elif schema_name == "dr_module_e":
            out = dr["module_e"]
        elif schema_name == "distillation_audit":
            out = {
                "item_verdicts": [
                    {
                        "item_ref": "module_e.claims[0]",
                        "verdict": "supported",
                        "reason": "ok",
                        "checked_page": 1,
                    }
                ],
                "omissions": [],
                "equation_audit": [],
                "global_flags": [],
            }
        else:
            out = {
                "links": [
                    {
                        "claim_key": "C-001",
                        "target_id": "VAR-000027",
                        "relation": "defines_threshold_for",
                        "rationale": "DoLP upper bound defines threshold for dolp_max.",
                        "confidence": 0.95,
                    }
                ],
                "proposed_rules": [],
                "proposed_vocabulary": [],
                "operational_summary": "Defines physical DoLP <= 1.0 bound for multicapture fusion.",
            }
        return {
            "model": payload["model"],
            "choices": [{"message": {"content": json.dumps(out)}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 200, "cost": 0.01},
        }

    cache_dir = tmp_path / "llm_cache"
    log_path = tmp_path / "distillation_runs.jsonl"
    result = distill_document(
        prep,
        cfg,
        transport=fake_transport,  # type: ignore[arg-type]
        catalog_caps=caps,
        closed_vocabulary=[{"id": "VAR-000027", "name": "dolp_max"}],
        cache_dir=cache_dir,
        run_log_path=log_path,
    )
    assert result.gate1.passed is True
    assert d_attempts["n"] == 2  # Targeted retry fixed module D!
    assert result.gate2.passed is True
    assert log_path.is_file()
    assert len(log_path.read_text(encoding="utf-8").splitlines()) == len(result.runs)

    # Render deterministic L4 Markdown + CLM + glossary
    md = render_l4_markdown(
        result.record,
        upstream_origin={
            "extractor_model": cfg.extractor_model,
            "auditor_model": cfg.auditor_model,
            "template_version": "v1",
            "input_sha256": prep.input_sha256,
        },
        source_citation="Hong et al. (2001)",
    )
    for anchor in REQUIRED_L4_ANCHORS:
        assert f"{{#{anchor}}}" in md
    assert "verification_level: pending_visual_check" in md
    assert "C:\\" not in md

    claims = render_claim_rows(result.record)
    assert len(claims) == 1
    assert claims[0]["claim_id"] == "CLM-000001"
    assert claims[0]["verification_level"] == "pending_visual_check"
    assert len(render_glossary_candidates(result.record)) == 2


def test_benchmark_model_selection_rule() -> None:
    ext_a = compute_extractor_score(
        "anthropic/claude-sonnet-5.5",
        [{"id": str(i)} for i in range(10)],
        [{"id": str(i)} for i in range(10)],
        matched_gold_keys={str(i) for i in range(10)},
        supported_count=10,
        verbatim_valid_count=10,
        numeric_total=5,
        numeric_exact_count=5,
        locator_correct_count=10,
        equation_total=2,
        equation_equiv_count=2,
        schema_attempts_total=5,
        schema_first_try_ok=5,
        unsupported_after_gate1=0,
        total_cost_usd=2.5,
        total_latency_s=50.0,
        doc_count=10,
    )
    ext_b = ModelBenchmarkScore(
        model_id="google/gemini-3.1-pro-preview",
        family="google",
        recall=0.95,
        precision_supported=0.98,
        verbatim_quote_rate=0.99,
        numeric_fidelity=1.0,
        locator_accuracy=0.98,
        equation_equivalence=0.96,
        first_attempt_schema_validity=0.98,
        hallucination_rate=0.0,
        auditor_error_detection=None,
        mean_cost_usd=0.20,
        mean_latency_s=4.0,
    )
    winner = select_winning_extractor([ext_b, ext_a])
    assert winner.model_id == "anthropic/claude-sonnet-5.5"

    aud_same = ModelBenchmarkScore(
        model_id="anthropic/claude-opus-5.5",
        family="anthropic",
        recall=0.0,
        precision_supported=0.0,
        verbatim_quote_rate=0.0,
        numeric_fidelity=0.0,
        locator_accuracy=0.0,
        equation_equivalence=0.0,
        first_attempt_schema_validity=0.0,
        hallucination_rate=0.0,
        auditor_error_detection=0.99,
        mean_cost_usd=0.40,
        mean_latency_s=6.0,
    )
    aud_diff = ModelBenchmarkScore(
        model_id="openai/gpt-6.2-sol",
        family="openai",
        recall=0.0,
        precision_supported=0.0,
        verbatim_quote_rate=0.0,
        numeric_fidelity=0.0,
        locator_accuracy=0.0,
        equation_equivalence=0.0,
        first_attempt_schema_validity=0.0,
        hallucination_rate=0.0,
        auditor_error_detection=0.94,
        mean_cost_usd=0.20,
        mean_latency_s=5.0,
    )
    chosen_aud = select_winning_auditor([aud_same, aud_diff], extractor_family=winner.family)
    assert chosen_aud.model_id == "openai/gpt-6.2-sol"


def test_quote_matching_tolerates_pdf_hyphen_loss_and_adjacent_page() -> None:
    """ADR 0005: PDF text drops line-break hyphens; printed/PDF page confusion is +-1."""
    page = "we propose to sort the rgb colour responses according to their rgchromaticity plane."
    quote = "sort the RGB colour responses according to their rg-chromaticity plane"
    assert verify_quote_on_page(quote, page)[0] is True
    # Short fragments must not be rescued by squashing (false-positive guard).
    assert verify_quote_on_page("a - b", "ab c d e f g")[0] is False
    # An unrelated quote still fails.
    assert verify_quote_on_page("completely different sentence about lasers", page)[0] is False


def test_gate1_accepts_quote_on_adjacent_page_but_flags_it() -> None:
    prep = _sample_prepared()
    dr = _valid_dr()
    ev = dr["module_e"]["claims"][0]["evidence"][0]
    real_page = next(p.pdf_page for p in prep.pages if ev["quote"].casefold() in p.text.casefold())
    ev["page_pdf"] = 2 if real_page == 1 else 1  # model declared the neighbouring page
    rep = run_gate1(dr, prep)
    assert rep.passed is True
    assert "page_adjusted" in rep.flags
    assert any(i.code == "page_adjusted" for i in rep.issues)
    # A quote absent from both neighbours is still rejected.
    ev["quote"] = "This fabricated sentence is nowhere in PDF."
    assert run_gate1(dr, prep).passed is False


def test_gate1_verifies_table_and_equation_evidence_by_kind() -> None:
    from metron_csk.distill.gates import verify_equation_locator, verify_table_cell_quote

    page = "Table 2 results. Sony SG mean 2.47 median 1.90 max 9.2 for HPPCC.\nXYZ = RGB * M (1)\n"
    assert verify_table_cell_quote("Sony mean 2.47 max 9.2", page) is True
    assert verify_table_cell_quote("Sony mean 2.48", page) is False  # number absent
    assert verify_table_cell_quote("no numbers here", page) is False
    assert verify_table_cell_quote("2.47 lasers photons quarks", page) is False  # words absent

    prep = _sample_prepared()
    p1 = prep.pages[0]
    assert verify_equation_locator("Eq. (1)", p1) is True
    assert verify_equation_locator("Eq. (7)", p1) is False
    assert verify_equation_locator("Section 2", p1) is False

    dr = _valid_dr()
    ev = dr["module_b"]["equations"][0]["evidence"][0]
    ev.update(quote="X Y Z = R G B * M ~ garbled math", quote_kind="equation", locator="Eq. (1)", page_pdf=1)
    rep = run_gate1(dr, prep)
    assert "equation_locator_match" in rep.flags
    ev["locator"] = "Eq. (9)"
    assert run_gate1(dr, prep).passed is False
