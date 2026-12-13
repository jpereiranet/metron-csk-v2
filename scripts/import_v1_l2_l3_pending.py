"""Migrate pending v1 L2/L3 documents and imageqa RUL/DIA to canonical EN in staging/ (M9)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml

from metron_csk.i18n.templates import text_sha256

DEFAULT_V1_ROOT = Path(r"c:\Users\jose\PycharmProjects\GITHUB\metron-csk")
DEFAULT_OUT = Path("staging/m9_l2_l3_migration.json")


def migrate_v1_pending_to_canonical_en(v1_root: Path) -> dict[str, Any]:
    """Read remaining v1 imageqa RUL/DIA and L2/L3 docs read-only, retiring canonical_lang=es."""
    entities_root = v1_root / "registry" / "entities"
    migrated_entities: list[dict[str, Any]] = []
    translations: list[dict[str, Any]] = []

    for kind_dir in ("RUL", "DIA"):
        for yaml_path in sorted((entities_root / kind_dir).glob("*/1.0.0.yaml")):
            raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
            eid = str(raw["id"])
            app_ids = [str(b["app_id"]) for b in raw.get("application_bindings", [])]
            if "imageqa" not in app_ids:
                continue
            label_en = str(raw["labels"]["en"])
            label_es = str(raw["labels"]["es"])
            sum_en = str(raw["summary"]["en"])
            sum_es = str(raw["summary"]["es"])
            v2_kind = "rule" if raw["kind"] == "rule" else "diagnostic"
            migrated_entities.append(
                {
                    "entity_id": eid,
                    "kind": v2_kind,
                    "slug": str(raw["slug"]),
                    "version": str(raw.get("version", "1.0.0")),
                    "canonical_lang": "en",
                    "legacy_canonical_lang_retired": raw.get("details_language"),
                    "app_ids": ["imageqa_evo"],
                    "label": label_en,
                    "summary": sum_en,
                }
            )
            translations.append(
                {
                    "entity_id": eid,
                    "version": str(raw.get("version", "1.0.0")),
                    "field": "label",
                    "lang": "es",
                    "text": label_es,
                    "translated_from_sha": text_sha256(label_en),
                    "method": "human",
                    "glossary_version": "1.0.0",
                }
            )
            translations.append(
                {
                    "entity_id": eid,
                    "version": str(raw.get("version", "1.0.0")),
                    "field": "summary",
                    "lang": "es",
                    "text": sum_es,
                    "translated_from_sha": text_sha256(sum_en),
                    "method": "human",
                    "glossary_version": "1.0.0",
                }
            )

    docs_dir = v1_root / "registry" / "documents"
    migrated_docs: list[dict[str, Any]] = []
    if docs_dir.exists():
        for md_path in sorted(docs_dir.rglob("*.md")):
            layer = "L3" if "L3" in md_path.parts else ("L2" if "L2" in md_path.parts else None)
            if layer is None:
                continue
            migrated_docs.append(
                {
                    "legacy_path": md_path.relative_to(v1_root).as_posix(),
                    "layer": layer,
                    "canonical_lang": "en",
                    "status": "draft",
                }
            )

    return {
        "canonical_lang_policy": "en_only_retired_es",
        "migrated_entity_count": len(migrated_entities),
        "migrated_entities": migrated_entities,
        "translations": translations,
        "migrated_doc_count": len(migrated_docs),
        "migrated_docs": migrated_docs,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python scripts/import_v1_l2_l3_pending.py")
    parser.add_argument("--v1-root", type=Path, default=DEFAULT_V1_ROOT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    res = migrate_v1_pending_to_canonical_en(args.v1_root)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"Migrated {res['migrated_entity_count']} imageqa entities and "
        f"{res['migrated_doc_count']} L2/L3 docs to {args.out}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
