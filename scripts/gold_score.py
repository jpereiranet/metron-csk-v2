"""Score the per-item auditor against the human labels exported from the gold review page."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from metron_csk.distill.goldset import score

REPO_ROOT = Path(__file__).resolve().parents[1]


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("labels", type=Path, help="labels.json exported from the review page")
    ap.add_argument(
        "--sample", type=Path, default=REPO_ROOT / "benchmarks/gold_set/auditor_items/sample.json"
    )
    args = ap.parse_args(argv)

    sample = json.loads(args.sample.read_text(encoding="utf-8"))
    exported = json.loads(args.labels.read_text(encoding="utf-8"))
    if exported.get("sample_id") != sample["sample_id"]:
        print(
            f"labels belong to sample {exported.get('sample_id')}, not {sample['sample_id']}",
            file=sys.stderr,
        )
        return 2
    args_ = (sample["items"], sample["population"], exported["labels"])
    out = {"unsure_excluded": score(*args_), "unsure_as_incorrect": score(*args_, unsure_as="incorrect")}
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
