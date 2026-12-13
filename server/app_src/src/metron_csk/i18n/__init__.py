"""Translations, glossary and staleness checks (milestones M2 and M9)."""

from metron_csk.i18n.templates import (
    canonical_json_sha256,
    extract_placeholders,
    is_translation_stale,
    text_sha256,
    validate_translation_placeholders,
)

__all__ = [
    "canonical_json_sha256",
    "extract_placeholders",
    "is_translation_stale",
    "text_sha256",
    "validate_translation_placeholders",
]
