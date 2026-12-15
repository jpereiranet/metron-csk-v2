"""Offline per-item re-evaluation of distilled records (design F0; no model calls).

For every ``staging/distill_v2/SRC-*`` with ``dr.json`` it re-runs the deterministic Gate 1 against the
PDF (current rules, ADR 0005), merges the stored audit verdicts and reports per-item acceptance,
per-module coverage and a provisional document grade. Writes ``_regate_report.json`` and, with
``--write-items``, one ``items.json`` per source.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from metron_csk.distill.gates import run_gate1
from metron_csk.distill.items import coverage, evaluate_items, grade
from metron_csk.distill.prepare import prepare_pdf

REPO_ROOT = Path(__file__).resolve().parents[1]


def regate_source(sdir: Path, pdf: Path, dr_name: str = "dr.json") -> dict[str, Any]:
    dr = json.loads((sdir / dr_name).read_text(encoding="utf-8"))
    audit_p, sum_p = sdir / "audit.json", sdir / "summary.json"
    audit: dict[str, Any] = json.loads(audit_p.read_text(encoding="utf-8")) if audit_p.exists() else {}
    gate2: dict[str, Any] = {}
    if sum_p.exists():
        g = json.loads(sum_p.read_text(encoding="utf-8")).get("gate2_summary")
        gate2 = g if isinstance(g, dict) else {}
    report = run_gate1(dr, prepare_pdf(pdf, source_id=sdir.name, render_dir=None))
    if "schema_invalid" in report.flags:
        return {"source_id": sdir.name, "grade": "unusable", "reason": "schema_invalid", "items": []}
    keyed = None
    ai = sdir / "audit_items.json"
    if ai.exists():
        ai_data = json.loads(ai.read_text(encoding="utf-8"))
        if ai_data.get("dr_name") == dr_name:
            keyed = ai_data["verdicts"]
    records, audit_stats = evaluate_items(
        dr,
        report.issues,
        audit_verdicts=audit.get("item_verdicts", []),
        gate2_kept=gate2.get("kept_refs", []),
        gate2_discarded=gate2.get("discarded_refs", []),
        gate2_disputed=gate2.get("disputed_refs", []),
        keyed_verdicts=keyed,
    )
    crit = sum(1 for o in audit.get("omissions", []) if o.get("severity") == "critical")
    cov_g1 = coverage(records, require_audit=False)
    cov_strict = coverage(records, require_audit=True)
    return {
        "source_id": sdir.name,
        "items_total": len(records),
        "g1_fail": sum(r.g1 == "fail" for r in records),
        "g1_adjusted": sum(r.g1 == "adjusted" for r in records),
        "g2": dict(Counter(r.g2 for r in records)),
        "accepted_g1_only": sum(r.accepted(require_audit=False) for r in records),
        "accepted_strict": sum(r.accepted(require_audit=True) for r in records),
        "coverage_g1_only": {k: round(v, 3) for k, v in cov_g1.items()},
        "coverage_strict": {k: round(v, 3) for k, v in cov_strict.items()},
        "grade_g1_only": grade(cov_g1, critical_omissions=crit),
        "grade_strict": grade(cov_strict, critical_omissions=crit),
        "critical_omissions": crit,
        **audit_stats,
        "items": [r.to_json() for r in records],
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--staging", type=Path, default=REPO_ROOT / "staging/distill_v2")
    ap.add_argument("--corpus", type=Path, default=REPO_ROOT / "staging/distill_corpus.yaml")
    ap.add_argument("--source", action="append", dest="sources")
    ap.add_argument("--dr-name", default="dr.json", help="Use dr.repaired.json where present")
    ap.add_argument("--write-items", action="store_true")
    args = ap.parse_args(argv)

    corpus = yaml.safe_load(args.corpus.read_text(encoding="utf-8"))
    pdfs = {s["src_id"]: Path(s["pdf"]) for s in corpus["sources"] if s.get("pdf")}
    results: list[dict[str, Any]] = []
    for sdir in sorted(p for p in args.staging.glob("SRC-*") if (p / "dr.json").exists()):
        if args.sources and sdir.name not in args.sources:
            continue
        pdf = pdfs.get(sdir.name)
        if pdf is None or not pdf.exists():
            results.append(
                {"source_id": sdir.name, "grade": "unknown", "reason": "pdf_not_found", "items": []}
            )
            continue
        name = args.dr_name if (sdir / args.dr_name).exists() else "dr.json"
        res = regate_source(sdir, pdf, name)
        results.append(res)
        if args.write_items and res["items"]:
            (sdir / "items.json").write_text(json.dumps(res["items"], indent=1) + "\n", encoding="utf-8")
    slim = [{k: v for k, v in r.items() if k != "items"} for r in results]
    ok = [r for r in slim if "items_total" in r]
    summary = {
        "sources": len(slim),
        "evaluated": len(ok),
        "items_total": sum(r["items_total"] for r in ok),
        "accepted_g1_only": sum(r["accepted_g1_only"] for r in ok),
        "accepted_strict": sum(r["accepted_strict"] for r in ok),
        "grade_g1_only": dict(Counter(r["grade_g1_only"] for r in ok)),
        "grade_strict": dict(Counter(r["grade_strict"] for r in ok)),
        "audit_refs_resolved": sum(r["audit_resolved"] for r in ok),
        "audit_refs_unresolved": sum(r["audit_unresolved"] for r in ok),
        "other": dict(Counter(r.get("reason", "") for r in slim if "items_total" not in r)),
    }
    (args.staging / "_regate_report.json").write_text(
        json.dumps({"summary": summary, "sources": slim}, indent=1) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
