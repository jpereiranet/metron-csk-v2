"""Build publishable K4 rows from per-item verified distillation records (design F4, ADR 0006).

A document is rendered only from items that passed Gate 1 *and* were judged ``supported`` by the
independent per-item audit. Documents are approved automatically for development use: they carry
``approval.mode = auto_dev``, keep ``verification_level = pending_visual_check`` and are never served
on the production channel. No network, no database, no wall-clock time.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from metron_csk.distill.ingest import ClaimIdRegistry, split_front_matter, split_sections
from metron_csk.distill.items import ItemRecord
from metron_csk.distill.render import render_claim_rows, render_l4_markdown

DOC_VERSION = "0.2.0"
_WITHHELD = "No verified problem statement is available for this source."
_TOKEN_RE = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


def _path(ref: str) -> list[str | int]:
    return [int(idx) if idx else name for name, idx in _TOKEN_RE.findall(ref)]


def filter_record(dr: Mapping[str, Any], accepted_refs: set[str], all_refs: Sequence[str]) -> dict[str, Any]:
    """Return a copy of ``dr`` without the evidence-bearing items that were not accepted."""
    out: dict[str, Any] = copy.deepcopy(dict(dr))
    rejected = [_path(r) for r in all_refs if r not in accepted_refs]

    def sort_key(path: list[str | int]) -> tuple[Any, ...]:
        return tuple((1, p) if isinstance(p, int) else (0, p) for p in path)

    # Children before parents and high indexes before low ones, so removals keep paths valid.
    for path in sorted(rejected, key=sort_key, reverse=True):
        parent: Any = out
        for part in path[:-1]:
            parent = parent[part]
        last = path[-1]
        if isinstance(last, int):
            del parent[last]
        elif last == "problem":
            parent[last] = {"statement": _WITHHELD, "evidence": []}
        else:
            parent[last] = None
    return out


@dataclass(slots=True)
class PublishableReport:
    documents: int = 0
    chunks: int = 0
    claims: int = 0
    accepted_items: int = 0
    total_items: int = 0
    skipped: dict[str, str] = field(default_factory=dict)


def build_source_rows(
    source_dir: Path, registry: ClaimIdRegistry, citation: str, zotero_key: str
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], int, int] | str:
    """Return ``(document, chunks, claims, accepted, total)`` or the reason the source is skipped."""
    src_id = source_dir.name
    items_path = source_dir / "items.json"
    if not items_path.exists():
        return "no_items"
    records = [
        ItemRecord(
            r["item_ref"],
            r["module"],
            r["item_key"],
            r["g1"],
            tuple(r.get("g1_codes", ())),
            r["g2"],
            r["deps_ok"],
        )
        for r in json.loads(items_path.read_text(encoding="utf-8"))
    ]
    accepted = {r.item_ref for r in records if r.accepted(require_audit=True)}
    if not accepted:
        return "no_accepted_items"
    dr_path = source_dir / "dr.repaired.json"
    if not dr_path.exists():
        dr_path = source_dir / "dr.json"
    dr = filter_record(
        json.loads(dr_path.read_text(encoding="utf-8")), accepted, [r.item_ref for r in records]
    )
    upstream = {
        "zotero_uri": f"zotero://select/library/items/{zotero_key}",
        "zotero_key": zotero_key,
        "citation": citation,
        "product_modules": ["core_science", "pro_calibration"],
        "kaas_exposure": "bounded",
        "ip_clearance": "third_party_quotes_bounded",
    }
    fm, body = split_front_matter(render_l4_markdown(dr, upstream_origin=upstream, source_citation=citation))
    fm["status"] = "reviewed"
    fm["approval"] = {
        "mode": "auto_dev",
        "basis": "gate1 + independent per-item audit",
        "accepted_items": len(accepted),
        "total_items": len(records),
    }
    document_id = f"DOC-{src_id}"
    document = {
        "document_id": document_id,
        "version": DOC_VERSION,
        "layer": "L4",
        "doc_type": "literature_distillation",
        "canonical_lang": "en",
        "status": "reviewed",
        "visibility": "licensed",
        "product_modules": list(upstream["product_modules"]),
        "source_id": src_id,
        "verification_level": "pending_visual_check",
        "frontmatter": fm,
    }
    chunks = [
        {
            "chunk_id": f"CHK-{src_id}-{anchor}-en",
            "document_id": document_id,
            "doc_version": DOC_VERSION,
            "anchor_id": anchor,
            "language": "en",
            "heading": heading,
            "ordinal": i,
            "content": content or heading,
        }
        for i, (anchor, heading, content) in enumerate(split_sections(body), start=1)
    ]
    chunk_ids = {c["chunk_id"] for c in chunks}
    claims = [
        {
            "claim_id": registry.assign(src_id, raw["local_claim_key"], raw["statement"]),
            "chunk_id": raw["chunk_id"] if raw["chunk_id"] in chunk_ids else None,
            **{k: raw[k] for k in ("claim_kind", "canonical_lang", "statement", "formal", "locator")},
            "verification_level": "pending_visual_check",
        }
        for raw in render_claim_rows(dr)
    ]
    unique = list({c["claim_id"]: c for c in claims}.values())
    return document, chunks, unique, len(accepted), len(records)


def build_bundle(
    base_bundle: Mapping[str, Any],
    staging_root: Path,
    registry: ClaimIdRegistry,
    sources: Sequence[Mapping[str, Any]],
    *,
    release_id: str,
    channel: str = "staging",
) -> tuple[dict[str, Any], PublishableReport]:
    """Return ``base_bundle`` extended with every publishable source of the corpus."""
    if channel == "production":
        raise ValueError("Automatically approved documents must never be released to production")
    bundle: dict[str, Any] = json.loads(json.dumps(dict(base_bundle)))
    bundle["release_id"] = release_id
    bundle["channel"] = channel
    for key in ("documents", "chunks", "claims"):
        bundle[key] = list(bundle.get(key, []))
    report = PublishableReport()
    for source in sorted(sources, key=lambda s: str(s["src_id"])):
        sid = str(source["src_id"])
        sdir = staging_root / sid
        if not sdir.is_dir():
            report.skipped[sid] = str(source.get("status") or "not_distilled")
            continue
        rows = build_source_rows(
            sdir, registry, str(source.get("citation") or ""), str(source.get("zotero_key") or "")
        )
        if isinstance(rows, str):
            report.skipped[sid] = rows
            continue
        document, chunks, claims, accepted, total = rows
        bundle["documents"].append(document)
        bundle["chunks"].extend(chunks)
        bundle["claims"].extend(claims)
        report.documents += 1
        report.chunks += len(chunks)
        report.claims += len(claims)
        report.accepted_items += accepted
        report.total_items += total
    return bundle, report
