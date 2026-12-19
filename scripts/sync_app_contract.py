"""Store what an application exports: its capability manifest, tool contract and capability ids.

Decision points and procedures are checked against them whenever a release is published.

    python scripts/sync_app_contract.py path/to/manifest.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from metron_csk.capabilities.contract import CONTRACT_SUFFIX, contract_from_manifest
from metron_csk.capabilities.identity import REGISTRY_NAME, load_registry, save_registry, update_registry

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "knowledge" / "contracts")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    contract = contract_from_manifest(manifest)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    stored = args.out_dir / f"{manifest['app_id']}.manifest.json"
    previous = json.loads(stored.read_text(encoding="utf-8")) if stored.exists() else None
    ids_path = args.out_dir / REGISTRY_NAME
    registry = load_registry(ids_path) if ids_path.exists() else {}
    added, changed = update_registry(registry, manifest, previous)
    save_registry(ids_path, registry)
    text = json.dumps(manifest, indent=1, ensure_ascii=False) + "\n"
    stored.write_text(text, encoding="utf-8", newline="\n")
    print(f"{stored.name}: {len(added)} new tools {added}, {len(changed)} changed")
    out = args.out_dir / f"{contract['app_id']}{CONTRACT_SUFFIX}"
    out.write_text(json.dumps(contract, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{out.name}: {len(contract['tools'])} tools, app {contract['app_version']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
