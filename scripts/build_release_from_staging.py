"""Build a staging release bundle that adds distilled K4 documents, chunks and claims.

Reads ``staging/distill_v2/SRC-*`` read-only, assigns global claim ids through the append-only
registry ``knowledge/registries/claim_ids.json`` and writes a bundle for the ``staging`` channel.
Everything is ingested as ``draft`` / ``pending_visual_check``; production is refused.

Example (PowerShell)::

    conda run -n metron-csk-v2 python scripts/build_release_from_staging.py --release-id 2026.12.15-k4-staging
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from metron_csk.distill.ingest import ClaimIdRegistry, build_k4_bundle
from metron_csk.store.validator import validate_release_bundle

REPO_ROOT = Path(__file__).resolve().parents[1]


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", type=Path, default=REPO_ROOT / "knowledge/releases/m9_multiapp_bundle.json")
    ap.add_argument("--staging", type=Path, default=REPO_ROOT / "staging/distill_v2")
    ap.add_argument("--registry", type=Path, default=REPO_ROOT / "knowledge/registries/claim_ids.json")
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "staging/k4_staging_bundle.json")
    ap.add_argument("--release-id", required=True)
    ap.add_argument("--only-gate1-passed", action="store_true")
    ap.add_argument("--source", action="append", dest="sources", help="Restrict to this SRC id")
    ap.add_argument(
        "--claim-policy",
        choices=("audited", "all"),
        default="audited",
        help="audited (default): only claims kept by Gate 2; all: every extracted claim",
    )
    ap.add_argument("--dry-run", action="store_true", help="Do not write the registry or bundle")
    args = ap.parse_args(argv)

    base = json.loads(args.base.read_text(encoding="utf-8"))
    registry = ClaimIdRegistry.load(args.registry)
    bundle, rep = build_k4_bundle(
        base,
        args.staging,
        registry,
        release_id=args.release_id,
        only_gate1_passed=args.only_gate1_passed,
        source_ids=args.sources,
        claim_policy=args.claim_policy,
    )
    issues = validate_release_bundle(bundle, schemas_dir=REPO_ROOT / "schemas")
    print(
        f"sources={len(rep.sources_ingested)} skipped={len(rep.sources_skipped)} "
        f"documents={rep.documents} chunks={rep.chunks} claims={rep.claims} "
        f"dropped_claims={rep.claims_dropped} excluded={rep.claims_excluded} "
        f"gate1_failed_sources={rep.gate1_failed_sources}"
    )
    for sid, why in sorted(rep.sources_skipped.items())[:10]:
        print(f"  skipped {sid}: {why}")
    if issues:
        for it in issues[:20]:
            print(f"  ISSUE {it.code} {it.path}: {it.message}")
        print(f"{len(issues)} validation issue(s); nothing written.")
        return 1
    if args.dry_run:
        print("dry-run: nothing written.")
        return 0
    registry.save(args.registry)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {args.out} and {args.registry} ({len(registry)} claim ids).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
