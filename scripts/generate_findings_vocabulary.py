"""Generate the ``finding.*`` state variables of an application from observed tool results.

Input: a JSON object mapping fact names (``finding.<tool>.<path>``) to observed values (scalars or
lists of strings), as produced by the application's decision checkpoint.
Output: a ``*.findings.yaml`` vocabulary file.
Existing ids are preserved, so regenerating with more observations only appends variables.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml

from metron_csk.logic.vocabulary import VAR_NAME_RE

FIRST_ID = 700001


def _value_type(value: Any) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "float"
    if isinstance(value, list):
        return "list"
    return "string"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("facts", type=Path, nargs="+", help="JSON files with observed facts")
    ap.add_argument("--app-id", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    known: dict[str, dict[str, Any]] = {}
    if args.out.exists():
        for item in yaml.safe_load(args.out.read_text(encoding="utf-8"))["variables"]:
            known[item["var_name"]] = item
    next_id = 1 + max((int(v["entity_id"][4:]) for v in known.values()), default=FIRST_ID - 1)

    observed: dict[str, Any] = {}
    for path in args.facts:
        observed.update(json.loads(path.read_text(encoding="utf-8")))

    added = 0
    for name in sorted(observed):
        if name in known or not name.startswith("finding.") or not VAR_NAME_RE.match(name):
            continue
        known[name] = {
            "entity_id": f"VAR-{next_id:06d}",
            "var_name": name,
            "value_type": _value_type(observed[name]),
        }
        next_id += 1
        added += 1

    doc = {
        "schema_version": "1.0",
        "app_id": args.app_id,
        "generated_by": "scripts/generate_findings_vocabulary.py",
        "variables": sorted(known.values(), key=lambda v: v["entity_id"]),
    }
    args.out.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"{len(known)} variables ({added} new) -> {args.out.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
