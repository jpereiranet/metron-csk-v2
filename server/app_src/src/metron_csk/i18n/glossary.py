"""Glossary-assisted translation channel and graduated review workflow (M9)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from metron_csk.i18n.templates import text_sha256, validate_translation_placeholders

REVIEW_LEVELS = ("machine_draft", "machine_reviewed", "human")


@dataclass(frozen=True, slots=True)
class GlossaryEntry:
    term_id: str
    lang: str
    term: str
    kind: str  # preferred | alias | deprecated | abbreviation
    entity_id: str | None = None
    definition: str | None = None

    def to_bundle_row(self) -> dict[str, Any]:
        return {
            "term_id": self.term_id,
            "entity_id": self.entity_id,
            "lang": self.lang,
            "term": self.term,
            "kind": self.kind,
            "definition": self.definition,
        }


class GlossaryRegistry:
    """In-memory domain glossary enforcing preferred terms and graduated review."""

    def __init__(self, entries: Sequence[GlossaryEntry] = ()) -> None:
        self._entries: list[GlossaryEntry] = list(entries)

    def add(self, entry: GlossaryEntry) -> None:
        self._entries.append(entry)

    def preferred_terms(self, lang: str) -> dict[str, str]:
        return {
            e.term_id: e.term
            for e in self._entries
            if e.lang == lang and e.kind == "preferred"
        }

    def deprecated_terms(self, lang: str) -> set[str]:
        return {
            e.term.lower()
            for e in self._entries
            if e.lang == lang and e.kind == "deprecated"
        }

    def validate_translation(
        self,
        *,
        source_en: str,
        translated_text: str,
        lang: str,
    ) -> list[str]:
        """Verify placeholders match source_en and no deprecated glossary term is used."""
        issues = list(validate_translation_placeholders(source_en, translated_text))
        lowered = translated_text.lower()
        for bad in sorted(self.deprecated_terms(lang)):
            if bad in lowered:
                issues.append(f"Deprecated glossary term {bad!r} found in {lang!r} translation")
        return issues

    def promote_translation(
        self,
        row: Mapping[str, Any],
        *,
        target_method: str,
        reviewer: str,
        reviewed_at: str,
        source_en: str,
    ) -> dict[str, Any]:
        """Promote a translation through machine_draft -> machine_reviewed -> human."""
        if target_method not in REVIEW_LEVELS:
            raise ValueError(f"Invalid translation method {target_method!r}")
        current = str(row["method"])
        if REVIEW_LEVELS.index(target_method) < REVIEW_LEVELS.index(current):
            raise ValueError(f"Cannot demote translation from {current!r} to {target_method!r}")
        issues = self.validate_translation(
            source_en=source_en,
            translated_text=str(row["text"]),
            lang=str(row["lang"]),
        )
        if issues:
            raise ValueError("Translation validation failed: " + "; ".join(issues))
        out = dict(row)
        out["method"] = target_method
        out["reviewer"] = reviewer
        out["reviewed_at"] = reviewed_at
        out["translated_from_sha"] = text_sha256(source_en)
        return out

    def to_bundle_rows(self) -> list[dict[str, Any]]:
        return [e.to_bundle_row() for e in self._entries]


def default_m9_glossary() -> GlossaryRegistry:
    """Return canonical domain glossary covering EN, ES, and FR."""
    entries = [
        GlossaryEntry("TRM-0001", "en", "Region of Interest (ROI)", "preferred"),
        GlossaryEntry("TRM-0001", "es", "Región de interés (ROI)", "preferred"),
        GlossaryEntry("TRM-0001", "fr", "Région d'intérêt (ROI)", "preferred"),
        GlossaryEntry("TRM-0002", "en", "Degree of Linear Polarization (DoLP)", "preferred"),
        GlossaryEntry("TRM-0002", "es", "Grado de polarización lineal (DoLP)", "preferred"),
        GlossaryEntry("TRM-0002", "fr", "Degré de polarisation linéaire (DoLP)", "preferred"),
        GlossaryEntry("TRM-0003", "en", "CIEDE2000 (ΔE00)", "preferred"),
        GlossaryEntry("TRM-0003", "es", "CIEDE2000 (ΔE00)", "preferred"),
        GlossaryEntry("TRM-0003", "fr", "CIEDE2000 (ΔE00)", "preferred"),
        GlossaryEntry("TRM-0004", "es", "delta e español", "deprecated"),
    ]
    return GlossaryRegistry(entries)
