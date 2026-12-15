"""Targeted symbol repair of distilled records (design F3). Writes ``dr.repaired.json`` only.

Costs model calls (one per source with undefined equation variables). ``--dry-run`` only counts what
would be requested. Never overwrites ``dr.json``; nothing is promoted.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

import yaml
from dotenv import load_dotenv

from metron_csk.distill.openrouter import (
    DistillationConfig,
    call_openrouter_structured,
    check_openrouter_catalog,
)
from metron_csk.distill.prepare import prepare_pdf
from metron_csk.distill.repair import missing_symbols, repair_symbols

REPO_ROOT = Path(__file__).resolve().parents[1]


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--staging", type=Path, default=REPO_ROOT / "staging/distill_v2")
    ap.add_argument("--corpus", type=Path, default=REPO_ROOT / "staging/distill_corpus.yaml")
    ap.add_argument("--config", type=Path, default=REPO_ROOT / "config/distill_models.yaml")
    ap.add_argument("--source", action="append", dest="sources")
    ap.add_argument("--limit", type=int, default=0, help="Max sources to repair (0 = all)")
    ap.add_argument("--redo", action="store_true", help="Repair again even if repair_symbols.json exists")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    load_dotenv(REPO_ROOT / ".env")

    corpus = yaml.safe_load(args.corpus.read_text(encoding="utf-8"))
    pdfs = {s["src_id"]: Path(s["pdf"]) for s in corpus["sources"] if s.get("pdf")}
    todo = []
    for sdir in sorted(p for p in args.staging.glob("SRC-*") if (p / "dr.json").exists()):
        if args.sources and sdir.name not in args.sources:
            continue
        dr = json.loads((sdir / "dr.json").read_text(encoding="utf-8"))
        try:
            miss = missing_symbols(dr)
        except (KeyError, TypeError):
            continue
        if (sdir / "repair_symbols.json").exists() and not args.redo:
            continue
        if miss and sdir.name in pdfs and pdfs[sdir.name].exists():
            todo.append((sdir, dr, miss))
    if args.limit:
        todo = todo[: args.limit]
    print(
        f"sources with undefined variables: {len(todo)}; symbols requested: {sum(len(m) for *_, m in todo)}"
    )
    if args.dry_run:
        return 0

    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("OPENROUTER_API_KEY is required (set in .env or environment).")
    cfg = DistillationConfig.from_yaml(args.config)
    caps = check_openrouter_catalog(cfg)
    supports_temp = caps[cfg.extractor_model].supports_temperature if cfg.extractor_model in caps else False
    transport = functools.partial(call_openrouter_structured, api_key=api_key)
    total = 0.0
    for sdir, dr, _ in todo:
        prepared = prepare_pdf(pdfs[sdir.name], source_id=sdir.name, render_dir=None)
        merged, rep = repair_symbols(
            dr,
            prepared,
            cfg,
            lambda payload: transport(payload=payload),
            cache_dir=args.staging / ".cache",
            run_log_path=args.staging / "distillation_runs.jsonl",
            supports_temperature=supports_temp,
        )
        (sdir / "dr.repaired.json").write_text(json.dumps(merged, indent=2), encoding="utf-8")
        (sdir / "repair_symbols.json").write_text(json.dumps(rep.to_json(), indent=2), encoding="utf-8")
        total += rep.cost_usd
        print(
            f"{sdir.name}: requested={len(rep.requested)} repaired={len(rep.repaired)} "
            f"unresolved={len(rep.unresolved)} rejected={len(rep.rejected_by_gate)} "
            f"errors={len(rep.errors)} cost=${rep.cost_usd:.4f}"
        )
    print(f"total cost ${total:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
