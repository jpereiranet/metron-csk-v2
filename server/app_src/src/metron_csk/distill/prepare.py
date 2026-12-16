"""Pass 0 deterministic PDF preparation and Gate 0 quality checks (design §18.3, §18.6)."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import pymupdf


DOI_PATTERN = re.compile(r"\b10\.\d{4,9}/[-._;()/:a-z0-9]+", re.IGNORECASE)
REF_HEADING_RE = re.compile(
    r"(?:^|\n)\s*(?:\d+(?:\.\d+)*\.?\s+)?(?:references|bibliography|literatura citada)\s*(?:\n|$)",
    re.IGNORECASE,
)
SECTION_HEADING_RE = re.compile(
    r"^(?:(?:\d+(?:\.\d+)*|[A-Z])\s+[A-Z][^\n]{2,90}|(?:Abstract|Introduction|Methods|Results|Discussion|Conclusion|Conclusions|References|Annex\s+[A-Z0-9]+))$",
    re.MULTILINE,
)
NUMBERED_EQ_RE = re.compile(r"^(.{3,160}?)\s*\((\d+(?:\.\d+)*)\)\s*$", re.MULTILINE)
NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?%?")


@dataclass(frozen=True, slots=True)
class PreparedPage:
    """Extracted text and metadata for a single PDF page."""

    pdf_page: int
    printed_page: str
    text: str
    char_count: int
    tables: tuple[dict[str, Any], ...]
    equations: tuple[dict[str, Any], ...]
    needs_image: bool


@dataclass(frozen=True, slots=True)
class PreparedDocument:
    """Output of Pass 0 deterministic PDF preparation."""

    source_id: str
    input_sha256: str
    page_count: int
    pages: tuple[PreparedPage, ...]
    page_map: dict[int, str]
    sections: tuple[dict[str, Any], ...]
    key_image_pages: tuple[int, ...]
    trimmed_reference_from_page: int | None = None

    def to_paginated_text(self, page_numbers: Sequence[int] | None = None) -> str:
        """Render paginated prompt text with explicit PDF/printed page headers (§18.5.2)."""
        allowed = set(page_numbers) if page_numbers is not None else None
        blocks: list[str] = []
        for pg in self.pages:
            if allowed is not None and pg.pdf_page not in allowed:
                continue
            blocks.append(
                f"=== PDF p.{pg.pdf_page} | printed p.{pg.printed_page} ===\n{pg.text}"
            )
        return "\n\n".join(blocks)


@dataclass(frozen=True, slots=True)
class Gate0Report:
    """Gate 0 quality assessment on prepared PDF pages."""

    passed: bool
    total_pages: int
    low_text_pages: tuple[int, ...]
    table_count: int
    equation_count: int
    warnings: tuple[str, ...]


def verify_pdf_doi(pages: Sequence[PreparedPage], expected_doi: str | None) -> None:
    """Reject an unambiguous first-page DOI conflict; absence is not verification."""
    if not expected_doi or not pages:
        return

    def normalize(value: str) -> str:
        val = value.casefold().strip().removeprefix("https://doi.org/").rstrip(".,;:")
        while val.endswith(")") and val.count(")") > val.count("("):
            val = val[:-1]
        return val

    found = {normalize(m.group()) for m in DOI_PATTERN.finditer(pages[0].text)}
    if len(found) == 1 and normalize(expected_doi) not in found:
        raise ValueError(
            f"PDF DOI ({next(iter(found))}) conflicts with source DOI ({normalize(expected_doi)})"
        )


def _infer_printed_page(page: pymupdf.Page, text: str, pdf_page: int) -> str:
    label = str(page.get_label() or "").strip()  # type: ignore[no-untyped-call]
    if label and label != str(pdf_page):
        return label
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if lines:
        for edge_line in (lines[0], lines[-1]):
            m_num = re.fullmatch(r"(?:p\.?\s*)?(\d{1,5}|[ivxlcdm]{1,8}|[A-Z]-\d{1,3})", edge_line, re.I)
            if m_num:
                return m_num.group(1)
    return label or str(pdf_page)


def _extract_ordered_text(page: pymupdf.Page) -> str:
    blocks: list[Any] = list(page.get_text("blocks", sort=True))  # type: ignore[no-untyped-call]
    width = float(page.rect.width) if page.rect.width else 600.0
    left = [b for b in blocks if str(b[4]).strip() and b[0] < width * 0.5 and (b[2] - b[0]) < width * 0.6]
    right = [b for b in blocks if str(b[4]).strip() and b[0] >= width * 0.5 and (b[2] - b[0]) < width * 0.6]
    full = [b for b in blocks if str(b[4]).strip() and (b[2] - b[0]) >= width * 0.6]
    ordered = (
        sorted(full, key=lambda b: b[1])
        + sorted(left, key=lambda b: b[1])
        + sorted(right, key=lambda b: b[1])
    )
    return "\n".join(str(b[4]).strip() for b in ordered)


def _extract_tables(page: pymupdf.Page, pdf_page: int) -> tuple[dict[str, Any], ...]:
    tables_out: list[dict[str, Any]] = []
    finder: Any = page.find_tables()  # type: ignore[no-untyped-call]
    for idx, tab in enumerate(finder.tables, start=1):
        rows = tab.extract()
        numeric_tokens: list[str] = []
        md_lines: list[str] = []
        for r_idx, row in enumerate(rows):
            cells = [str(c).replace("\n", " ").strip() if c is not None else "" for c in row]
            md_lines.append("| " + " | ".join(cells) + " |")
            if r_idx == 0:
                md_lines.append("| " + " | ".join("---" for _ in cells) + " |")
            for cell in cells:
                numeric_tokens.extend(NUMBER_TOKEN_RE.findall(cell))
        tables_out.append(
            {
                "table_index": idx,
                "pdf_page": pdf_page,
                "markdown": "\n".join(md_lines),
                "numeric_values": numeric_tokens,
            }
        )
    return tuple(tables_out)


def _extract_equations(text: str, pdf_page: int) -> tuple[dict[str, Any], ...]:
    eqs: list[dict[str, Any]] = []
    for match in NUMBERED_EQ_RE.finditer(text):
        expr = match.group(1).strip()
        eq_num = match.group(2).strip()
        if any(sym in expr for sym in ("=", "≈", "≤", "≥", "∑", "∫", "+", "-", "/")) and len(expr) >= 4:
            eqs.append({"eq_number": eq_num, "pdf_page": pdf_page, "raw_text": expr})
    return tuple(eqs)


def trim_trailing_reference_pages(pages: Sequence[PreparedPage]) -> tuple[list[PreparedPage], int | None]:
    """Drop trailing bibliography-only pages (>= 65% into the document) to save tokens."""
    items = list(pages)
    if len(items) <= 4:
        return items, None
    cutoff = max(2, int(len(items) * 0.65))
    for idx in range(cutoff, len(items)):
        if REF_HEADING_RE.search(items[idx].text[:800]):
            return items[: idx + 1], items[idx].pdf_page
    return items, None


def chunk_pages_by_budget(
    pages: Sequence[PreparedPage],
    *,
    max_chars: int = 120_000,
    overlap_pages: int = 1,
) -> list[list[PreparedPage]]:
    """Split long documents into page windows with overlap for multi-pass extraction."""
    if not pages:
        return []
    chunks: list[list[PreparedPage]] = []
    start = 0
    n = len(pages)
    while start < n:
        cur: list[PreparedPage] = []
        total = 0
        idx = start
        while idx < n:
            pg = pages[idx]
            cost = len(pg.text) + 64
            if cur and total + cost > max_chars:
                break
            cur.append(pg)
            total += cost
            idx += 1
        chunks.append(cur)
        if idx >= n:
            break
        start = max(start + 1, idx - max(0, overlap_pages))
    return chunks


def prepare_pdf(
    pdf_path: Path,
    source_id: str,
    *,
    expected_doi: str | None = None,
    trim_references: bool = True,
    render_dir: Path | None = None,
    low_text_threshold: int = 120,
) -> PreparedDocument:
    """Execute deterministic Pass 0 preparation on a local PDF file."""
    pdf_bytes = pdf_path.read_bytes()
    input_sha = hashlib.sha256(pdf_bytes).hexdigest()

    raw_pages: list[PreparedPage] = []
    sections: list[dict[str, Any]] = []
    key_image_pages: list[int] = []

    # Imported on first use: pymupdf belongs to the ``distill`` extra.
    import pymupdf

    with pymupdf.open(pdf_path) as doc:  # type: ignore[no-untyped-call]
        for idx, page in enumerate(doc, start=1):
            text = _extract_ordered_text(page)
            printed = _infer_printed_page(page, text, idx)
            tables = _extract_tables(page, idx)
            equations = _extract_equations(text, idx)
            low_text = len(text.strip()) < low_text_threshold
            needs_image = low_text or bool(tables) or bool(equations)
            if needs_image:
                key_image_pages.append(idx)
            for m in SECTION_HEADING_RE.finditer(text):
                sections.append({"pdf_page": idx, "printed_page": printed, "heading": m.group(0).strip()})
            raw_pages.append(
                PreparedPage(
                    pdf_page=idx,
                    printed_page=printed,
                    text=text,
                    char_count=len(text),
                    tables=tables,
                    equations=equations,
                    needs_image=needs_image,
                )
            )

        if render_dir is not None and key_image_pages:
            render_dir.mkdir(parents=True, exist_ok=True)
            for p_num in key_image_pages:
                pix = doc[p_num - 1].get_pixmap(dpi=150)
                pix.save(render_dir / f"{source_id}_p{p_num:04d}.png")

    verify_pdf_doi(raw_pages, expected_doi)
    kept_pages, trimmed_from = (
        trim_trailing_reference_pages(raw_pages) if trim_references else (raw_pages, None)
    )
    page_map = {p.pdf_page: p.printed_page for p in kept_pages}
    kept_set = {p.pdf_page for p in kept_pages}

    return PreparedDocument(
        source_id=source_id,
        input_sha256=input_sha,
        page_count=len(kept_pages),
        pages=tuple(kept_pages),
        page_map=page_map,
        sections=tuple(s for s in sections if s["pdf_page"] in kept_set),
        key_image_pages=tuple(p for p in key_image_pages if p in kept_set),
        trimmed_reference_from_page=trimmed_from,
    )


def gate0_check_preparation(
    prepared: PreparedDocument,
    *,
    min_chars_per_page: int = 80,
) -> Gate0Report:
    """Gate 0: assess text extractability and flag scanned/low-text pages."""
    low_pages = tuple(p.pdf_page for p in prepared.pages if p.char_count < min_chars_per_page)
    table_count = sum(len(p.tables) for p in prepared.pages)
    eq_count = sum(len(p.equations) for p in prepared.pages)
    warnings: list[str] = []
    if prepared.page_count == 0:
        warnings.append("Document has zero extracted pages")
    elif len(low_pages) / prepared.page_count > 0.5:
        warnings.append(
            f"{len(low_pages)}/{prepared.page_count} pages have low text density; "
            "multimodal image mode required"
        )
    passed = prepared.page_count > 0 and len(low_pages) < prepared.page_count
    return Gate0Report(
        passed=passed,
        total_pages=prepared.page_count,
        low_text_pages=low_pages,
        table_count=table_count,
        equation_count=eq_count,
        warnings=tuple(warnings),
    )
