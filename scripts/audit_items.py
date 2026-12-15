"""Full per-item audit of distilled records (design F2). Writes ``audit_items.json`` per source.

Uses ``dr.repaired.json`` when present, else ``dr.json``. Costs auditor-model calls; ``--dry-run``
only counts the items that would be audited. Re-running skips sources already audited unless ``--redo``.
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

from metron_csk.distill.audit_items import audit_items, select_items_to_audit
from metron_csk.distill.gates import run_gate1
from metron_csk.distill.items import evaluate_items
from metron_csk.distill.openrouter import (
    DistillationConfig,
    call_openrouter_structured,
    check_openrouter_catalog,
)
from metron_csk.distill.prepare import prepare_pdf

REPO_ROOT = Path(__file__).resolve().parents[1]


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--staging", type=Path, default=REPO_ROOT / "staging/distill_v2")
    ap.add_argument("--corpus", type=Path, default=REPO_ROOT / "staging/distill_corpus.yaml")
    ap.add_argument("--config", type=Path, default=REPO_ROOT / "config/distill_models.yaml")
    ap.add_argument("--source", action="append", dest="sources")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--batch-size", type=int, default=40)
    ap.add_argument("--redo", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    load_dotenv(REPO_ROOT / ".env")

    corpus = yaml.safe_load(args.corpus.read_text(encoding="utf-8"))
    pdfs = {s["src_id"]: Path(s["pdf"]) for s in corpus["sources"] if s.get("pdf")}
    todo = [
        p
        for p in sorted(args.staging.glob("SRC-*"))
        if (p / "dr.json").exists()
        and p.name in pdfs
        and pdfs[p.name].exists()
        and (not args.sources or p.name in args.sources)
        and (args.redo or not (p / "audit_items.json").exists())
    ]
    if args.limit:
        todo = todo[: args.limit]

    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    cfg = DistillationConfig.from_yaml(args.config)
    supports_temp = False
    transport = None
    if not args.dry_run:
        if not api_key:
            raise SystemExit("OPENROUTER_API_KEY is required (set in .env or environment).")
        caps = check_openrouter_catalog(cfg)
        supports_temp = caps[cfg.auditor_model].supports_temperature if cfg.auditor_model in caps else False
        transport = functools.partial(call_openrouter_structured, api_key=api_key)

    total_items, total_cost = 0, 0.0
    for sdir in todo:
        name = "dr.repaired.json" if (sdir / "dr.repaired.json").exists() else "dr.json"
        dr = json.loads((sdir / name).read_text(encoding="utf-8"))
        prepared = prepare_pdf(pdfs[sdir.name], source_id=sdir.name, render_dir=None)
        gate = run_gate1(dr, prepared)
        if "schema_invalid" in gate.flags:
            print(f"{sdir.name}: schema_invalid, skipped")
            continue
        records, _ = evaluate_items(dr, gate.issues)
        n = sum(len(v) for v in select_items_to_audit(dr, records).values())
        total_items += n
        if args.dry_run:
            print(f"{sdir.name}: {n} items to audit")
            continue
        assert transport is not None
        res = audit_items(
            dr,
            records,
            prepared,
            cfg,
            lambda payload: transport(payload=payload),
            batch_size=args.batch_size,
            cache_dir=args.staging / ".cache",
            run_log_path=args.staging / "distillation_runs.jsonl",
            supports_temperature=supports_temp,
        )
        out = res.to_json()
        out["dr_name"] = name
        (sdir / "audit_items.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
        total_cost += res.cost_usd
        print(
            f"{sdir.name}: items={n} audited={res.audited} missing={len(res.missing)} "
            f"errors={len(res.errors)} cost=${res.cost_usd:.4f}"
        )
    print(f"sources={len(todo)} items={total_items} total cost ${total_cost:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
