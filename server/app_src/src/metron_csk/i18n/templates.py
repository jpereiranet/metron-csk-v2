"""Canonical hashing, parameterized message templates, and staleness checks (design §17)."""

from __future__ import annotations

import hashlib
import json
import string
from typing import Any

_FORMATTER = string.Formatter()


def text_sha256(text: str) -> str:
    """Return lowercase hex SHA-256 of UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_json_sha256(data: Any) -> str:
    """Return deterministic SHA-256 over canonical JSON serialization."""
    serialized = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return text_sha256(serialized)


def extract_placeholders(template: str) -> tuple[str, ...]:
    """Extract sorted unique named placeholders from a Python format template."""
    names: set[str] = set()
    for _, field_name, _, _ in _FORMATTER.parse(template):
        if field_name is not None:
            if field_name == "":
                raise ValueError(f"Positional/empty placeholder {{}} is forbidden in template: {template!r}")
            names.add(field_name)
    return tuple(sorted(names))


def validate_translation_placeholders(source_text: str, translated_text: str) -> list[str]:
    """Verify that translated_text preserves the exact named placeholders of source_text."""
    errors: list[str] = []
    try:
        src_ph = set(extract_placeholders(source_text))
    except ValueError as exc:
        return [str(exc)]
    try:
        dst_ph = set(extract_placeholders(translated_text))
    except ValueError as exc:
        return [str(exc)]

    missing = sorted(src_ph - dst_ph)
    extra = sorted(dst_ph - src_ph)
    if missing:
        errors.append(f"Translation is missing placeholders: {missing}")
    if extra:
        errors.append(f"Translation introduces unexpected placeholders: {extra}")
    return errors


def is_translation_stale(source_text: str, translated_from_sha: str) -> bool:
    """Return True when the canonical English source text no longer matches translated_from_sha."""
    return text_sha256(source_text) != translated_from_sha
