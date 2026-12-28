"""Watch Markdown documentation (playbooks) and turn it into publishable L3 documents."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_HEADING_RE = re.compile(r"^#{1,2}\s+(.+?)\s*$")
_ANCHOR_RE = re.compile(r"\s*\{#([A-Za-z0-9_-]+)\}$")


@dataclass(frozen=True, slots=True)
class DocChange:
    document_id: str
    path: Path
    state: str  # new | changed | unchanged | removed
    revision: int
    sha256: str
    source: Mapping[str, Any]


def slugify(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "_", folded).strip("_") or "section"


def scan(root: Path, sources: Sequence[Mapping[str, Any]], manifest: Mapping[str, Any]) -> list[DocChange]:
    """Compare the watched files with the manifest of what was last synced."""
    changes: list[DocChange] = []
    seen: set[str] = set()
    for source in sources:
        folder = (root / str(source["path"])).resolve()
        if not folder.is_dir():
            raise FileNotFoundError(f"Watched folder {source['path']!r} does not exist")
        for path in sorted(folder.glob(str(source.get("glob", "*.md")))):
            doc_id = f"DOC-{source['id']}-{slugify(path.stem)}"
            seen.add(doc_id)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            known = manifest.get(doc_id)
            if known is None:
                state, revision = "new", 1
            elif known["sha256"] != digest:
                state, revision = "changed", int(known["revision"]) + 1
            else:
                state, revision = "unchanged", int(known["revision"])
            changes.append(DocChange(doc_id, path, state, revision, digest, source))
    for doc_id, known in manifest.items():
        if doc_id not in seen:
            changes.append(DocChange(doc_id, Path(), "removed", int(known["revision"]), known["sha256"], {}))
    return changes


def split_markdown(text: str) -> list[tuple[str, str, str]]:
    """Return ``(anchor, heading, content)`` per level-1/2 section, with unique anchors.

    A heading ending in ``{#name}`` takes that anchor and loses the mark; any other takes its own text.
    Both are slugified: an anchor is ``snake_case`` even when the file writes it with hyphens.
    """
    sections: list[tuple[str, list[str]]] = [("Introduction", [])]
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        m = None if in_fence else _HEADING_RE.match(line)
        if m:
            sections.append((m.group(1), []))
        else:
            sections[-1][1].append(line)
    out: list[tuple[str, str, str]] = []
    taken: set[str] = set()
    for heading, lines in sections:
        content = "\n".join(lines).strip()
        if not content:
            continue
        explicit = _ANCHOR_RE.search(heading)
        if explicit:
            heading = heading[: explicit.start()]
        base = slugify(explicit.group(1) if explicit else heading)
        anchor, n = base, 1
        while anchor in taken:
            n += 1
            anchor = f"{base}_{n}"
        taken.add(anchor)
        out.append((anchor, heading, content))
    return out


def to_rows(change: DocChange) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Build the document and chunk rows for one watched file at its current revision."""
    version = f"0.{change.revision}.0"
    lang = str(change.source.get("lang", "en"))
    document = {
        "document_id": change.document_id,
        "version": version,
        "layer": "L3",
        "doc_type": "playbook",
        "canonical_lang": lang,
        "status": "reviewed",
        "visibility": "licensed",
        "product_modules": list(change.source.get("product_modules", [])),
        "source_id": str(change.source["id"]),
        "verification_level": "pending_visual_check",
        "frontmatter": {
            "approval": {"mode": "auto_dev", "basis": "watched documentation"},
            "upstream_origin": {
                "citation": f"{change.source['id']}: {change.path.stem}",
                "sha256": change.sha256,
            },
        },
    }
    chunks = [
        {
            "chunk_id": f"CHK-{change.document_id}-{version}-{anchor}",
            "document_id": change.document_id,
            "doc_version": version,
            "anchor_id": anchor,
            "language": lang,
            "heading": heading,
            "ordinal": i,
            "content": content,
        }
        for i, (anchor, heading, content) in enumerate(
            split_markdown(change.path.read_text(encoding="utf-8")), start=1
        )
    ]
    return document, chunks


def load_manifest(path: Path) -> dict[str, Any]:
    return dict(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else {}


def manifest_after(changes: Sequence[DocChange]) -> dict[str, Any]:
    return {
        c.document_id: {"revision": c.revision, "sha256": c.sha256}
        for c in sorted(changes, key=lambda c: c.document_id)
        if c.state != "removed"
    }
