"""Idempotent batch runner with automatic fallback, resume, and review summary."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from distill_source import DEFAULT_MAX_PAGES, DEFAULT_MODELS_CFG, run_single_source  # noqa: E402

DEFAULT_FALLBACK_CFG = REPO_ROOT / "config" / "distill_models.fallback.yaml"

GOLD_BATCH: tuple[dict[str, Any], ...] = (
    {
        "src_id": "SRC-000004",
        "zotero_key": "GFISQ6W5",
        "group": "papers",
        "year": 1997,
        "kind_hint": "conference_paper",
        "citation": (
            "Finlayson, G. D., & Drew, M. S. (1997). "
            "White-point preserving color correction."
        ),
        "pdf": (
            r"H:\ZOTEROBD\storage\VXQPNARY\Finlayson y Drew - 1997 - "
            r"White-point preserving color correction.pdf"
        ),
    },
    {
        "src_id": "SRC-000028",
        "zotero_key": "Y73INWGN",
        "group": "papers",
        "year": 2023,
        "kind_hint": "journal_article",
        "citation": (
            "Abu Haila, et al. (2023). "
            "A cross-polarization as a possible cause for color shift in illumination."
        ),
        "pdf": (
            r"H:\ZOTEROBD\storage\8ZWT5HWB\Abu Haila et al. - 2023 - "
            r"A cross-polarization as a possible cause for color shift in illumination.pdf"
        ),
    },
    {
        "src_id": "SRC-000029",
        "zotero_key": "2HW5SYCD",
        "group": "papers",
        "year": 2007,
        "kind_hint": "journal_article",
        "citation": (
            "McCann, J. J., & Rizzi, A. (2007). "
            "Camera and visual veiling glare in HDR images."
        ),
        "pdf": (
            r"H:\ZOTEROBD\storage\SN3A3S9N\McCann y Rizzi - 2007 - "
            r"Camera and visual veiling glare in HDR images.pdf"
        ),
    },
    {
        "src_id": "SRC-000002",
        "zotero_key": "BJ8YE6X6",
        "group": "papers",
        "year": 2015,
        "kind_hint": "journal_article",
        "citation": (
            "Finlayson, G. D., Mackiewicz, M., & Hurlbert, A. (2015). "
            "Color Correction Using Root-Polynomial Regression."
        ),
        "pdf": (
            r"H:\ZOTEROBD\storage\FIVPFMLN\Finlayson et al. - 2015 - "
            r"Color Correction Using Root-Polynomial Regression.pdf"
        ),
    },
    {
        "src_id": "SRC-000005",
        "zotero_key": "7FP4GGS5",
        "group": "papers",
        "year": 2014,
        "kind_hint": "journal_article",
        "citation": (
            "Vazquez-Corral, J., et al. (2014). "
            "Perceptual Color Characterization of Cameras."
        ),
        "pdf": (
            r"H:\ZOTEROBD\storage\YTIHA76Q\Vazquez-Corral et al. - 2014 - "
            r"Perceptual Color Characterization of Cameras.pdf"
        ),
    },
    {
        "src_id": "SRC-000078",
        "zotero_key": "YTZUHFLF",
        "group": "specs",
        "year": 2012,
        "kind_hint": "standard_guideline",
        "citation": "van Dormolen, H. (2012). Metamorfoze Preservation Imaging Guidelines 1.0.",
        "pdf": r"H:\ZOTEROBD\storage\ES8WQDNU\Metamorfoze_Preservation_Imaging_Guidelines_1.0.pdf",
    },
    {
        "src_id": "SRC-000073",
        "zotero_key": "58FC9R8Q",
        "group": "specs",
        "year": 2021,
        "kind_hint": "technical_standard",
        "citation": (
            "ISO/TS 19264-1 (2021). Photography - Archiving systems - "
            "Image quality analysis - Part 1."
        ),
        "pdf": (
            r"H:\ZOTEROBD\storage\XTZ8LWWZ\ISO-TS 19264-1 (2021)_Phtography - "
            r"Archiving systems - Image quality analysis - Part 1, reflective o.pdf"
        ),
    },
    {
        "src_id": "SRC-000036",
        "zotero_key": "4PZ82EWF",
        "group": "specs",
        "year": 2023,
        "kind_hint": "technical_specification",
        "citation": "Adobe Inc. Digital Negative (DNG) Specification 1.7.1.0.",
        "pdf": r"H:\ZOTEROBD\storage\KFQ3Z6RZ\DNG_Spec_1_7_1_0.pdf",
    },
    {
        "src_id": "SRC-000037",
        "zotero_key": "43V8J6N5",
        "group": "specs",
        "year": 2022,
        "kind_hint": "technical_specification",
        "citation": (
            "ICC.1:2022-05. Image technology colour management - "
            "Architecture, profile format and data structure."
        ),
        "pdf": r"H:\ZOTEROBD\storage\43V8J6N5\ICC.1-2022-05.pdf",
    },
)


def _run_with_fallback(
    item: dict[str, Any],
    *,
    config_path: Path,
    fallback_config_path: Path | None,
    out_root: Path,
    max_pages: int | None,
) -> dict[str, Any]:
    src_id = str(item["src_id"])
    try:
        return run_single_source(
            source_id=src_id,
            pdf_path=Path(item["pdf"]),
            zotero_key=str(item["zotero_key"]),
            year=item["year"],
            citation=str(item["citation"]),
            kind_hint=str(item["kind_hint"]),
            config_path=config_path,
            out_root=out_root,
            max_pages=max_pages,
        )
    except Exception as primary_exc:
        if fallback_config_path is None or not fallback_config_path.is_file():
            raise
        print(
            f"[FALLBACK] {src_id}: primary failed ({type(primary_exc).__name__}: {primary_exc}); "
            f"retrying with {fallback_config_path.name}",
            flush=True,
        )
        summary = run_single_source(
            source_id=src_id,
            pdf_path=Path(item["pdf"]),
            zotero_key=str(item["zotero_key"]),
            year=item["year"],
            citation=str(item["citation"]),
            kind_hint=str(item["kind_hint"]),
            config_path=fallback_config_path,
            out_root=out_root,
            max_pages=max_pages,
        )
        summary["used_fallback_config"] = fallback_config_path.name
        (out_root / src_id / "summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        return summary


def main(argv: Sequence[str] | None = None) -> int:
    load_dotenv(REPO_ROOT / ".env")
    parser = argparse.ArgumentParser(prog="python scripts/distill_batch.py")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Optional YAML corpus manifest (e.g. staging/distill_corpus.yaml).",
    )
    parser.add_argument(
        "--pack",
        default="all",
        help="Pack name when using --manifest (e.g. pack_01 or all).",
    )
    parser.add_argument("--group", default="all")
    parser.add_argument("--config", type=Path, default=DEFAULT_MODELS_CFG)
    parser.add_argument("--fallback-config", type=Path, default=DEFAULT_FALLBACK_CFG)
    parser.add_argument("--out-root", type=Path, default=REPO_ROOT / "staging" / "distill_v2")
    parser.add_argument(
        "--max-pages",
        type=int,
        default=DEFAULT_MAX_PAGES,
        help="Skip PDFs exceeding this page count (0 to disable; default: 60).",
    )
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    max_pages = args.max_pages if args.max_pages > 0 else None

    if args.manifest is not None:
        manifest_data = yaml.safe_load(args.manifest.read_text(encoding="utf-8"))
        raw_sources = list(manifest_data.get("sources", []))
        selected = [
            item
            for item in raw_sources
            if item.get("pdf")
            and item.get("status") != "missing_pdf"
            and (args.pack == "all" or item.get("pack") == args.pack)
            and (args.group == "all" or item.get("group") == args.group)
        ]
    else:
        selected = [
            item for item in GOLD_BATCH if args.group == "all" or item["group"] == args.group
        ]
    results: list[dict[str, Any]] = []
    failed_ids: list[str] = []

    for item in selected:
        src_id = str(item["src_id"])
        doc_dir = args.out_root / src_id
        summary_path = doc_dir / "summary.json"
        failed_path = doc_dir / "failed.json"

        if summary_path.is_file() and not args.force:
            print(f"[SKIP] {src_id} already summarized at {summary_path}", flush=True)
            results.append(json.loads(summary_path.read_text(encoding="utf-8")))
            continue

        print(f"[START] {src_id} ({item['zotero_key']})", flush=True)
        try:
            summary = _run_with_fallback(
                item,
                config_path=args.config,
                fallback_config_path=args.fallback_config,
                out_root=args.out_root,
                max_pages=max_pages,
            )
            if failed_path.is_file():
                failed_path.unlink()
            if summary.get("status") == "skipped_oversize":
                print(
                    f"[SKIP-OVERSIZE] {src_id}: {summary['raw_page_count']} pages > "
                    f"max_pages={summary['max_pages']}",
                    flush=True,
                )
            else:
                print(
                    f"[DONE] {src_id}: cost=${summary['cost_usd']:.4f} "
                    f"claims={summary['claims_count']} "
                    f"gate1={summary['gate1_passed']} gate2={summary['gate2_passed']}",
                    flush=True,
                )
            results.append(summary)
        except Exception as exc:
            err_payload = {
                "source_id": src_id,
                "status": "failed",
                "error": f"{type(exc).__name__}: {exc}",
                "cost_usd": 0.0,
                "claims_count": 0,
                "gate1_passed": False,
                "gate2_passed": False,
                "gate1_issues": [],
            }
            doc_dir.mkdir(parents=True, exist_ok=True)
            failed_path.write_text(json.dumps(err_payload, indent=2), encoding="utf-8")
            failed_ids.append(src_id)
            print(f"[FAIL] {src_id}: {err_payload['error']}", flush=True)
            results.append(err_payload)

    skipped_oversize = [
        r["source_id"] for r in results if r.get("status") == "skipped_oversize"
    ]
    needs_review = [
        r["source_id"]
        for r in results
        if r.get("status") not in {"failed", "skipped_oversize"}
        and (int(r.get("claims_count", 0)) == 0 or not r.get("gate1_passed") or not r.get("gate2_passed"))
    ]
    agg = {
        "group": args.group,
        "count": len(results),
        "total_cost_usd": round(sum(float(r.get("cost_usd", 0.0)) for r in results), 6),
        "total_claims": sum(int(r.get("claims_count", 0)) for r in results),
        "failed_ids": failed_ids,
        "skipped_oversize_ids": skipped_oversize,
        "needs_review_ids": needs_review,
        "items": [
            {
                "source_id": r["source_id"],
                "status": r.get("status", "ok"),
                "used_fallback_config": r.get("used_fallback_config"),
                "cost_usd": r.get("cost_usd", 0.0),
                "claims_count": r.get("claims_count", 0),
                "gate1_passed": r.get("gate1_passed", False),
                "gate1_issues_count": len(r.get("gate1_issues", [])),
                "gate2_passed": r.get("gate2_passed", False),
            }
            for r in results
        ],
    }
    args.out_root.mkdir(parents=True, exist_ok=True)
    (args.out_root / f"batch_summary_{args.group}.json").write_text(
        json.dumps(agg, indent=2), encoding="utf-8"
    )
    print(json.dumps(agg, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
