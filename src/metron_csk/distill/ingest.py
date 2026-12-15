"""Deterministic ingestion of distilled staging output into a release bundle (K4 grounding).

Turns ``staging/distill_v2/SRC-*`` (rendered L4 Markdown, ``claims.json``, ``summary.json``) into
``documents``, ``chunks`` and ``claims`` rows of a release bundle, with:

* **Globally unique, stable claim ids.** Distillation numbers claims per source (``CLM-000001`` in
  every source). The :class:`ClaimIdRegistry` maps ``(source_id, local_claim_key, statement hash)``
  to a global ``CLM-nnnnnn`` and is append-only: the same content always gets the same id; changed
  content gets a *new* id (published versions are immutable). Ids below
  :data:`DISTILLED_CLAIM_ID_START` are reserved for curated claims.
* **No promotion.** Everything is ingested as ``draft`` / ``pending_visual_check`` with the
  deterministic gate results recorded in the document front matter. Nothing becomes ``verified`` here.

No network, no database, no wall-clock time.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DISTILLED_CLAIM_ID_START = 10001
DOC_VERSION = "0.1.0"
CLAIM_KINDS = frozenset(
    {"threshold", "convention", "precondition", "limitation", "definition", "procedure_hint"}
)
_HEADING_RE = re.compile(r"^##\s+(?P<heading>.+?)\s+\{#(?P<anchor>[a-z][a-z0-9_]*)\}\s*$")


def _sha8(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


class ClaimIdRegistry:
    """Append-only map from ``source:local_key:content_hash`` to a global ``CLM-nnnnnn`` id."""

    def __init__(self, ids: Mapping[str, str] | None = None, next_id: int | None = None) -> None:
        self._ids: dict[str, str] = dict(ids or {})
        used = [int(v.split("-")[1]) for v in self._ids.values()]
        floor = max([DISTILLED_CLAIM_ID_START - 1, *used]) + 1
        self._next = max(next_id or floor, floor)

    @staticmethod
    def key(source_id: str, local_key: str, statement: str) -> str:
        return f"{source_id}:{local_key}:{_sha8(statement)}"

    def assign(self, source_id: str, local_key: str, statement: str) -> str:
        k = self.key(source_id, local_key, statement)
        existing = self._ids.get(k)
        if existing is not None:
            return existing
        new_id = f"CLM-{self._next:06d}"
        self._next += 1
        self._ids[k] = new_id
        return new_id

    def __len__(self) -> int:
        return len(self._ids)

    def to_json(self) -> str:
        payload = {
            "schema_version": 1,
            "reserved_below": DISTILLED_CLAIM_ID_START,
            "next_id": self._next,
            "ids": dict(sorted(self._ids.items())),
        }
        return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"

    @classmethod
    def load(cls, path: Path) -> ClaimIdRegistry:
        if not path.exists():
            return cls()
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(data.get("ids", {}), data.get("next_id"))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json(), encoding="utf-8", newline="\n")


@dataclass(slots=True)
class IngestReport:
    sources_ingested: list[str] = field(default_factory=list)
    sources_skipped: dict[str, str] = field(default_factory=dict)
    documents: int = 0
    chunks: int = 0
    claims: int = 0
    claims_dropped: int = 0
    claims_excluded: dict[str, int] = field(default_factory=dict)
    gate1_failed_sources: int = 0


def split_front_matter(markdown: str) -> tuple[dict[str, Any], str]:
    """Split ``---`` YAML front matter from the Markdown body."""
    lines = markdown.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, markdown
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            fm = yaml.safe_load("\n".join(lines[1:i])) or {}
            return dict(fm), "\n".join(lines[i + 1 :])
    return {}, markdown


def split_sections(body: str) -> list[tuple[str, str, str]]:
    """Return ``(anchor, heading, content)`` for each ``## ... {#anchor}`` section, in order."""
    sections: list[tuple[str, str, list[str]]] = []
    for line in body.splitlines():
        m = _HEADING_RE.match(line)
        if m:
            sections.append((m.group("anchor"), m.group("heading"), []))
        elif sections:
            sections[-1][2].append(line)
    return [(a, h, "\n".join(c).strip()) for a, h, c in sections]


CLAIM_POLICIES = ("audited", "all")


def _claim_audit_status(source_dir: Path, local_key: str) -> str:
    """Return ``kept`` | ``discarded`` | ``disputed`` | ``unaudited`` | ``rejected`` for a claim.

    ``kept`` = Gate 2 kept it or the independent audit judged it ``supported``.
    """
    ref = f"module_e.claims[{local_key}]"
    summary_p, audit_p = source_dir / "summary.json", source_dir / "audit.json"
    gate2: Mapping[str, Any] = {}
    if summary_p.exists():
        g = json.loads(summary_p.read_text(encoding="utf-8")).get("gate2_summary")
        gate2 = g if isinstance(g, dict) else {}

    def listed(key: str) -> bool:
        return any(str(r).startswith(ref) for r in gate2.get(key, []) or [])

    if listed("discarded_refs"):
        return "discarded"
    if listed("disputed_refs"):
        return "disputed"
    if listed("kept_refs"):
        return "kept"
    if audit_p.exists():
        for v in json.loads(audit_p.read_text(encoding="utf-8")).get("item_verdicts", []):
            if str(v.get("item_ref", "")).startswith(ref):
                return "kept" if v.get("verdict") == "supported" else "rejected"
    return "unaudited"


def build_source_rows(
    source_dir: Path,
    registry: ClaimIdRegistry,
    *,
    claim_policy: str = "audited",
    excluded: dict[str, int] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], int]:
    """Build (document, chunks, claims, dropped_claims) for one distilled source directory."""
    src_id = source_dir.name
    doc_md = (source_dir / f"DOC-{src_id}.md").read_text(encoding="utf-8")
    fm, body = split_front_matter(doc_md)
    sections = split_sections(body)
    if not sections:
        raise ValueError(f"{src_id}: document has no anchored sections")
    anchors = [a for a, _, _ in sections]
    if len(set(anchors)) != len(anchors):
        raise ValueError(f"{src_id}: duplicate anchors")

    summary: dict[str, Any] = {}
    sp = source_dir / "summary.json"
    if sp.exists():
        summary = json.loads(sp.read_text(encoding="utf-8"))

    document_id = str(fm.get("document_id") or f"DOC-{src_id}")
    gates = {
        "gate0_passed": summary.get("gate0_passed"),
        "gate1_passed": bool(summary.get("gate1_passed", False)),
        "gate1_issue_count": len(summary.get("gate1_issues", []) or []),
        "gate2_passed": bool(summary.get("gate2_passed", False)),
    }
    frontmatter = dict(fm)
    frontmatter["distillation_gates"] = gates
    document = {
        "document_id": document_id,
        "version": DOC_VERSION,
        "layer": str(fm.get("layer", "L4")),
        "doc_type": str(fm.get("doc_type", "literature_distillation")),
        "canonical_lang": "en",
        "status": "draft",
        "visibility": "licensed",
        "product_modules": list(fm.get("product_modules", [])),
        "source_id": src_id,
        "verification_level": "pending_visual_check",
        "frontmatter": frontmatter,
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
        for i, (anchor, heading, content) in enumerate(sections, start=1)
    ]
    chunk_ids = {c["chunk_id"] for c in chunks}

    claims: list[dict[str, Any]] = []
    dropped = 0
    cp = source_dir / "claims.json"
    raw_claims: Sequence[Mapping[str, Any]] = (
        json.loads(cp.read_text(encoding="utf-8")) if cp.exists() else []
    )
    for raw in raw_claims:
        statement = str(raw.get("statement", "")).strip()
        locator = str(raw.get("locator", "")).strip()
        kind = str(raw.get("claim_kind", ""))
        chunk_id = raw.get("chunk_id")
        if not statement or not locator or kind not in CLAIM_KINDS:
            dropped += 1
            continue
        if claim_policy == "audited":
            status = _claim_audit_status(source_dir, str(raw.get("local_claim_key") or ""))
            if status != "kept":
                if excluded is not None:
                    excluded[status] = excluded.get(status, 0) + 1
                continue
        claims.append(
            {
                "claim_id": registry.assign(
                    src_id, str(raw.get("local_claim_key") or raw.get("claim_id")), statement
                ),
                "chunk_id": chunk_id if chunk_id in chunk_ids else None,
                "claim_kind": kind,
                "canonical_lang": "en",
                "statement": statement,
                "formal": raw.get("formal"),
                "locator": locator,
                "verification_level": "pending_visual_check",
            }
        )
    return document, chunks, claims, dropped


def build_k4_bundle(
    base_bundle: Mapping[str, Any],
    staging_root: Path,
    registry: ClaimIdRegistry,
    *,
    release_id: str,
    channel: str = "staging",
    only_gate1_passed: bool = False,
    source_ids: Iterable[str] | None = None,
    claim_policy: str = "audited",
) -> tuple[dict[str, Any], IngestReport]:
    """Return ``base_bundle`` extended with documents/chunks/claims from distilled sources."""
    if claim_policy not in CLAIM_POLICIES:
        raise ValueError(f"claim_policy must be one of {CLAIM_POLICIES}")
    if channel == "production":
        raise ValueError("Distilled drafts must never be ingested into the production channel")
    report = IngestReport()
    wanted = set(source_ids) if source_ids is not None else None
    bundle: dict[str, Any] = json.loads(json.dumps(dict(base_bundle)))
    bundle["release_id"] = release_id
    bundle["channel"] = channel
    documents: list[dict[str, Any]] = list(bundle.get("documents", []))
    chunks: list[dict[str, Any]] = list(bundle.get("chunks", []))
    claims: list[dict[str, Any]] = list(bundle.get("claims", []))
    seen_claims = {str(c["claim_id"]) for c in claims}

    for sdir in sorted(p for p in staging_root.glob("SRC-*") if p.is_dir()):
        sid = sdir.name
        if wanted is not None and sid not in wanted:
            continue
        if not (sdir / f"DOC-{sid}.md").exists() or not (sdir / "claims.json").exists():
            report.sources_skipped[sid] = "incomplete_output"
            continue
        if only_gate1_passed:
            summ = json.loads((sdir / "summary.json").read_text(encoding="utf-8"))
            if not summ.get("gate1_passed", False):
                report.sources_skipped[sid] = "gate1_failed"
                continue
        doc, ch, cl, dropped = build_source_rows(
            sdir, registry, claim_policy=claim_policy, excluded=report.claims_excluded
        )
        if not doc["frontmatter"]["distillation_gates"]["gate1_passed"]:
            report.gate1_failed_sources += 1
        for c in cl:
            if c["claim_id"] in seen_claims:
                raise ValueError(f"Claim id collision: {c['claim_id']} ({sid})")
            seen_claims.add(c["claim_id"])
        documents.append(doc)
        chunks.extend(ch)
        claims.extend(cl)
        report.sources_ingested.append(sid)
        report.documents += 1
        report.chunks += len(ch)
        report.claims += len(cl)
        report.claims_dropped += dropped

    bundle["documents"] = documents
    bundle["chunks"] = chunks
    bundle["claims"] = claims
    return bundle, report
