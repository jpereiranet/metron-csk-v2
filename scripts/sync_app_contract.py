"""Store the tool contract of an application from its exported capability manifest.

The decision points of that application are checked against it whenever a release is published.

    python scripts/sync_app_contract.py path/to/manifest.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from metron_csk.capabilities.contract import CONTRACT_SUFFIX, contract_from_manifest

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "knowledge" / "contracts")
    args = parser.parse_args()
    contract = contract_from_manifest(json.loads(args.manifest.read_text(encoding="utf-8")))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out = args.out_dir / f"{contract['app_id']}{CONTRACT_SUFFIX}"
    out.write_text(json.dumps(contract, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{out.name}: {len(contract['tools'])} tools, app {contract['app_version']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
