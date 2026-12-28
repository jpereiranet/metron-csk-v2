"""Documents written by hand that a person has reviewed, and so enter the base releases.

A draft lives under ``staging/``. ``review`` copies it to ``knowledge/documents/<app_id>/<source_id>/`` and
records who reviewed which text; only what is recorded there is released. The document id is
``DOC-<source_id>-<file name>``, and each review of a changed text makes a new version.

Usage, run by the person who has read the files:
``python -m metron_csk.authored_documents review FILES --app APP_ID --source SOURCE_ID --reviewer NAME``
followed by ``python -m metron_csk.catalog_knowledge``.
"""

from __future__ import annotations

import argparse
import glob
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from metron_csk.i18n.templates import text_sha256
from metron_csk.studio import docs

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCUMENTS_DIR = REPO_ROOT / "knowledge" / "documents"
LEDGER_NAME = "reviews.yaml"
PRODUCT_MODULES = ("core_science",)


def load_ledger(folder: Path = DOCUMENTS_DIR) -> list[dict[str, Any]]:
    path = folder / LEDGER_NAME
    if not path.exists():
        return []
    return list((yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("documents", []))


def review(
    files: Sequence[Path],
    *,
    app_id: str,
    source_id: str,
    reviewer: str,
    reviewed_at: str,
    folder: Path = DOCUMENTS_DIR,
) -> list[str]:
    """Record the review of ``files`` and return the ids of the documents that are new or changed."""
    if not reviewer.strip():
        raise ValueError("A review needs the name of the person who made it")
    ledger = {entry["document_id"]: entry for entry in load_ledger(folder)}
    changed: list[str] = []
    for file in files:
        document_id = f"DOC-{source_id}-{docs.slugify(file.stem)}"
        text = file.read_text(encoding="utf-8")
        known = ledger.get(document_id)
        if known is not None and known["sha256"] == text_sha256(text):
            continue
        target = folder / app_id / source_id / file.name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        ledger[document_id] = {
            "document_id": document_id,
            "app_id": app_id,
            "source_id": source_id,
            "file": target.relative_to(folder).as_posix(),
            "revision": 1 if known is None else int(known["revision"]) + 1,
            "sha256": text_sha256(text),
            "reviewer": reviewer,
            "reviewed_at": reviewed_at,
        }
        changed.append(document_id)
    if changed:
        rows = [ledger[key] for key in sorted(ledger)]
        (folder / LEDGER_NAME).write_text(
            yaml.safe_dump({"documents": rows}, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
            newline="\n",
        )
    return changed


def release_rows(
    app_ids: Sequence[str], folder: Path = DOCUMENTS_DIR
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The document and chunk rows of the reviewed documents of these applications."""
    documents: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []
    for entry in load_ledger(folder):
        if entry["app_id"] not in app_ids:
            continue
        path = folder / str(entry["file"])
        if text_sha256(path.read_text(encoding="utf-8")) != entry["sha256"]:
            raise ValueError(f"{entry['document_id']} changed after its review: review it again")
        document, rows = docs.to_rows(
            docs.DocChange(
                str(entry["document_id"]),
                path,
                "changed",
                int(entry["revision"]),
                str(entry["sha256"]),
                {"id": entry["source_id"], "lang": "en", "product_modules": PRODUCT_MODULES},
            )
        )
        # Above any version ``studio publish`` gives a watched file, and approved by a person, not by a rule.
        version = f"{entry['revision']}.0.0"
        document |= {"version": version, "doc_type": str(entry["source_id"])}
        document["frontmatter"]["approval"] = {
            "mode": "human",
            "reviewer": entry["reviewer"],
            "reviewed_at": entry["reviewed_at"],
        }
        for row in rows:
            row["doc_version"] = version
            row["chunk_id"] = f"CHK-{entry['document_id']}-{version}-{row['anchor_id']}"
        documents.append(document)
        chunks.extend(rows)
    return documents, chunks


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="metron_csk.authored_documents")
    command = parser.add_subparsers(dest="command", required=True).add_parser("review")
    command.add_argument("files", nargs="+", help="Markdown files or patterns")
    command.add_argument("--app", required=True)
    command.add_argument("--source", required=True)
    command.add_argument("--reviewer", required=True)
    args = parser.parse_args(argv)

    # PowerShell and cmd pass patterns through unexpanded.
    files = [Path(match) for pattern in args.files for match in sorted(glob.glob(pattern)) or [pattern]]
    changed = review(
        files,
        app_id=args.app,
        source_id=args.source,
        reviewer=args.reviewer,
        reviewed_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    print(f"{len(changed)} of {len(files)} document(s) recorded as reviewed by {args.reviewer}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
