"""Import v1 corpus_manifest.yaml (read-only) + Zotero SQLite into staging/distill_corpus.yaml."""

from __future__ import annotations

import argparse
import re
import shutil
import sqlite3
import tempfile
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pymupdf
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_V1_MANIFEST = Path(
    r"C:\Users\jose\PycharmProjects\GITHUB\metron-csk\bibliography_corpus\corpus_manifest.yaml"
)
DEFAULT_ZOTERO_DB = Path(r"H:\ZOTEROBD\zotero.sqlite")
DEFAULT_ZOTERO_STORAGE = Path(r"H:\ZOTEROBD\storage")
DEFAULT_OUT_PATH = REPO_ROOT / "staging" / "distill_corpus.yaml"
DEFAULT_MAX_PAGES = 60


def _load_zotero_index(
    zotero_db: Path, storage_dir: Path
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    tmp = Path(tempfile.gettempdir()) / "metron_zotero_ro_copy.sqlite"
    shutil.copy2(zotero_db, tmp)
    try:
        con = sqlite3.connect(tmp)
        cur = con.cursor()

        # Titles & years by item key
        cur.execute(
            """
            SELECT i.key, it.typeName, f.fieldName, idv.value
            FROM items i
            JOIN itemTypes it ON it.itemTypeID = i.itemTypeID
            LEFT JOIN itemData id ON id.itemID = i.itemID
            LEFT JOIN fields f ON f.fieldID = id.fieldID
            LEFT JOIN itemDataValues idv ON idv.valueID = id.valueID
            WHERE f.fieldName IN ('title', 'date')
            """
        )
        meta: dict[str, dict[str, Any]] = {}
        for key, item_type, field_name, val in cur.fetchall():
            entry = meta.setdefault(str(key), {"item_type": str(item_type), "pdfs": []})
            if field_name == "title":
                entry["title"] = str(val)
            elif field_name == "date":
                m = re.search(r"\b(19|20)\d{2}\b", str(val))
                if m:
                    entry["year"] = int(m.group(0))

        # PDF attachments
        cur.execute(
            """
            SELECT parent.key, att.key, ia.path
            FROM itemAttachments ia
            JOIN items att ON att.itemID = ia.itemID
            JOIN items parent ON parent.itemID = ia.parentItemID
            WHERE ia.contentType = 'application/pdf'
            """
        )
        for parent_key, att_key, rel_path in cur.fetchall():
            if not rel_path or not str(rel_path).startswith("storage:"):
                continue
            fname = str(rel_path).split("storage:", 1)[1]
            pdf_path = storage_dir / str(att_key) / fname
            if pdf_path.is_file():
                meta.setdefault(str(parent_key), {"item_type": "unknown", "pdfs": []})[
                    "pdfs"
                ].append(pdf_path)

        # Items tagged csk:corpus
        cur.execute(
            """
            SELECT DISTINCT i.key
            FROM items i
            JOIN itemTags itg ON itg.itemID = i.itemID
            JOIN tags t ON t.tagID = itg.tagID
            WHERE t.name = 'csk:corpus'
            """
        )
        corpus_keys = {str(r[0]) for r in cur.fetchall()}
        con.close()
        return meta, corpus_keys
    finally:
        tmp.unlink(missing_ok=True)


def _kind_hint_from_zotero(item_type: str) -> str:
    mapping = {
        "journalArticle": "journal_article",
        "conferencePaper": "conference_paper",
        "standard": "technical_standard",
        "report": "technical_report",
        "book": "book",
        "bookSection": "book_chapter",
        "thesis": "thesis",
    }
    return mapping.get(item_type, "journal_article")


def build_corpus_manifest(
    *,
    v1_manifest_path: Path = DEFAULT_V1_MANIFEST,
    zotero_db: Path = DEFAULT_ZOTERO_DB,
    storage_dir: Path = DEFAULT_ZOTERO_STORAGE,
    out_path: Path = DEFAULT_OUT_PATH,
    max_pages: int = DEFAULT_MAX_PAGES,
    pack_size: int = 20,
) -> dict[str, Any]:
    """Build staging/distill_corpus.yaml from v1 corpus_manifest + local Zotero PDFs."""
    v1_data = yaml.safe_load(v1_manifest_path.read_text(encoding="utf-8"))
    v1_sources: list[dict[str, Any]] = list(v1_data.get("sources", []))

    zot_meta, corpus_tag_keys = _load_zotero_index(zotero_db, storage_dir)
    records: list[dict[str, Any]] = []
    known_keys: set[str] = set()
    ready_idx = 0

    for src in v1_sources:
        src_id = str(src["src_id"])
        primary_key = str(src["zotero_key"])
        alt_keys = [str(k) for k in src.get("alternate_zotero_keys", [])]
        candidate_keys = [primary_key, *alt_keys]
        known_keys.update(candidate_keys)

        chosen_key = primary_key
        chosen_meta: dict[str, Any] = {}
        chosen_pdf: Path | None = None
        for k in candidate_keys:
            m = zot_meta.get(k)
            if m and m.get("pdfs"):
                chosen_key = k
                chosen_meta = m
                chosen_pdf = m["pdfs"][0]
                break
        if chosen_pdf is None and primary_key in zot_meta:
            chosen_meta = zot_meta[primary_key]

        raw_pages: int | None = None
        if chosen_pdf is not None:
            try:
                with pymupdf.open(chosen_pdf) as doc:  # type: ignore[no-untyped-call]
                    raw_pages = len(doc)
            except Exception:
                raw_pages = None

        if chosen_pdf is None:
            status = "missing_pdf"
            pack_name = None
        elif raw_pages is not None and raw_pages > max_pages:
            status = "oversize"
            pack_name = None
        else:
            status = "ready"
            ready_idx += 1
            pack_num = ((ready_idx - 1) // pack_size) + 1
            pack_name = f"pack_{pack_num:02d}"

        records.append(
            {
                "src_id": src_id,
                "zotero_key": chosen_key,
                "slug": str(src.get("slug", "")),
                "group": str(src.get("wave", "corpus")),
                "pack": pack_name,
                "year": chosen_meta.get("year", "unknown"),
                "kind_hint": _kind_hint_from_zotero(str(chosen_meta.get("item_type", ""))),
                "citation": str(chosen_meta.get("title") or src.get("slug", src_id)),
                "pdf": str(chosen_pdf) if chosen_pdf is not None else None,
                "raw_page_count": raw_pages,
                "status": status,
                "provenance": {
                    "legacy": {
                        "source_repo": "metron-csk",
                        "source_file": "bibliography_corpus/corpus_manifest.yaml",
                        "legacy_src_id": src_id,
                        "legacy_distillation_doc_id": src.get("distillation_doc_id"),
                    }
                },
            }
        )

    extra_zotero_keys = sorted(k for k in corpus_tag_keys if k not in known_keys)
    counts = Counter(r["status"] for r in records)
    packs = sorted({r["pack"] for r in records if r["pack"] is not None})

    payload = {
        "schema_version": "1.0",
        "max_pages_policy": max_pages,
        "pack_size": pack_size,
        "summary": {
            "total_v1_sources": len(records),
            "ready": counts.get("ready", 0),
            "oversize": counts.get("oversize", 0),
            "missing_pdf": counts.get("missing_pdf", 0),
            "packs": packs,
            "extra_zotero_csk_corpus_keys": extra_zotero_keys,
        },
        "sources": records,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return dict(payload["summary"])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python scripts/import_v1_corpus_manifest.py")
    parser.add_argument("--max-pages", type=int, default=DEFAULT_MAX_PAGES)
    parser.add_argument("--pack-size", type=int, default=20)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_PATH)
    args = parser.parse_args(argv)

    summary = build_corpus_manifest(
        out_path=args.out,
        max_pages=args.max_pages,
        pack_size=args.pack_size,
    )
    print(yaml.safe_dump(summary, sort_keys=False), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
