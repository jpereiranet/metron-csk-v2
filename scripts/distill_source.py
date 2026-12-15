"""Run Pass 0 -> Pass 1/Gate 1 -> Pass 2/Gate 2 -> Pass 3 -> Render to staging/ for one PDF source."""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pymupdf
import yaml
from dotenv import load_dotenv

from metron_csk.distill.openrouter import (
    DistillationConfig,
    check_openrouter_catalog,
    distill_document,
)
from metron_csk.distill.prepare import gate0_check_preparation, prepare_pdf
from metron_csk.distill.render import (
    render_claim_rows,
    render_glossary_candidates,
    render_l4_markdown,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODELS_CFG = REPO_ROOT / "config" / "distill_models.yaml"
DEFAULT_VOCAB_PATH = REPO_ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml"
DEFAULT_STAGING_DIR = REPO_ROOT / "staging" / "distill"
DEFAULT_MAX_PAGES = 60


def _load_closed_vocabulary(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        vars_list = raw.get("state_vars") or raw.get("variables") or []
        return [dict(v) for v in vars_list if isinstance(v, dict)]
    if isinstance(raw, list):
        return [dict(v) for v in raw if isinstance(v, dict)]
    return []


def run_single_source(
    *,
    source_id: str,
    pdf_path: Path,
    zotero_key: str,
    year: int | str = "unknown",
    citation: str = "",
    kind_hint: str = "journal_article",
    original_language: str = "en",
    config_path: Path = DEFAULT_MODELS_CFG,
    vocab_path: Path = DEFAULT_VOCAB_PATH,
    out_root: Path = DEFAULT_STAGING_DIR,
    max_pages: int | None = DEFAULT_MAX_PAGES,
) -> dict[str, Any]:
    """Prepare, distill, audit, and render a single PDF into ``staging/distill/<source_id>``."""
    with pymupdf.open(pdf_path) as doc:  # type: ignore[no-untyped-call]
        raw_page_count = len(doc)

    if max_pages and raw_page_count > max_pages:
        out_dir = out_root / source_id
        out_dir.mkdir(parents=True, exist_ok=True)
        skipped_summary: dict[str, Any] = {
            "source_id": source_id,
            "status": "skipped_oversize",
            "raw_page_count": raw_page_count,
            "max_pages": max_pages,
            "claims_count": 0,
            "glossary_count": 0,
            "cost_usd": 0.0,
            "gate1_passed": False,
            "gate2_passed": False,
            "gate1_issues": [],
            "out_dir": str(out_dir),
        }
        (out_dir / "summary.json").write_text(
            json.dumps(skipped_summary, indent=2), encoding="utf-8"
        )
        return skipped_summary

    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("OPENROUTER_API_KEY is required (set in .env or environment).")

    cfg = DistillationConfig.from_yaml(config_path)
    caps = check_openrouter_catalog(cfg)
    vocab = _load_closed_vocabulary(vocab_path)

    out_dir = out_root / source_id
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = out_root / ".cache"
    run_log_path = out_root / "distillation_runs.jsonl"

    prepared = prepare_pdf(pdf_path, source_id=source_id, render_dir=out_dir / "pages")
    gate0 = gate0_check_preparation(prepared)

    result = distill_document(
        prepared,
        cfg,
        api_key=api_key,
        catalog_caps=caps,
        closed_vocabulary=vocab,
        cache_dir=cache_dir,
        run_log_path=run_log_path,
        kind_hint=kind_hint,
        year=year,
        original_language=original_language,
    )

    upstream_origin = {
        "zotero_uri": f"zotero://select/library/items/{zotero_key}",
        "zotero_key": zotero_key,
        "input_sha256": prepared.input_sha256,
        "product_modules": ["core_science", "pro_calibration"],
        "kaas_exposure": "bounded",
        "ip_clearance": "third_party_quotes_bounded",
    }
    markdown = render_l4_markdown(
        result.record,
        upstream_origin=upstream_origin,
        source_citation=citation,
    )
    claims = render_claim_rows(result.record)
    glossary = render_glossary_candidates(result.record)

    (out_dir / "dr.json").write_text(json.dumps(result.record, indent=2), encoding="utf-8")
    (out_dir / "audit.json").write_text(
        json.dumps(result.audit_verdict, indent=2), encoding="utf-8"
    )
    (out_dir / f"DOC-{source_id}.md").write_text(markdown, encoding="utf-8")
    (out_dir / "claims.json").write_text(json.dumps(claims, indent=2), encoding="utf-8")
    (out_dir / "glossary.json").write_text(json.dumps(glossary, indent=2), encoding="utf-8")

    total_cost = sum(r.cost_usd for r in result.runs)
    total_prompt = sum(r.prompt_tokens for r in result.runs)
    total_completion = sum(r.completion_tokens for r in result.runs)
    total_reasoning = sum(r.reasoning_tokens for r in result.runs)
    total_cached = sum(r.cached_tokens for r in result.runs)
    total_latency = sum(r.latency_ms for r in result.runs) / 1000.0

    summary = {
        "source_id": source_id,
        "pages_kept": prepared.page_count,
        "gate0_passed": gate0.passed,
        "gate0_warnings": list(gate0.warnings),
        "gate1_passed": result.gate1.passed,
        "gate1_issues": [f"{i.item_ref}: [{i.code}] {i.message}" for i in result.gate1.issues],
        "gate2_passed": result.gate2.passed,
        "gate2_summary": dataclasses.asdict(result.gate2),
        "claims_count": len(claims),
        "glossary_count": len(glossary),
        "calls_count": len(result.runs),
        "cost_usd": round(total_cost, 6),
        "tokens": {
            "prompt": total_prompt,
            "completion": total_completion,
            "reasoning": total_reasoning,
            "cached": total_cached,
        },
        "latency_s": round(total_latency, 2),
        "out_dir": str(out_dir),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    load_dotenv(REPO_ROOT / ".env")
    parser = argparse.ArgumentParser(prog="python scripts/distill_source.py")
    parser.add_argument("--src-id", required=True)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--zotero-key", required=True)
    parser.add_argument("--year", default="unknown")
    parser.add_argument("--citation", default="")
    parser.add_argument("--kind-hint", default="journal_article")
    parser.add_argument("--lang", default="en")
    parser.add_argument("--config", type=Path, default=DEFAULT_MODELS_CFG)
    parser.add_argument("--out-root", type=Path, default=DEFAULT_STAGING_DIR)
    parser.add_argument(
        "--max-pages",
        type=int,
        default=DEFAULT_MAX_PAGES,
        help="Skip PDFs exceeding this page count (0 to disable; default: 60).",
    )
    args = parser.parse_args(argv)

    summary = run_single_source(
        source_id=args.src_id,
        pdf_path=args.pdf,
        zotero_key=args.zotero_key,
        year=args.year,
        citation=args.citation,
        kind_hint=args.kind_hint,
        original_language=args.lang,
        config_path=args.config,
        out_root=args.out_root,
        max_pages=args.max_pages if args.max_pages > 0 else None,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
