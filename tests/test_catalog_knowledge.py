"""The base releases are generated from ``knowledge/catalog`` and never edited by hand."""

from __future__ import annotations

import pytest

from metron_csk.catalog_knowledge import (
    RELEASE_DIR,
    build_multiapp_bundle,
    build_reference_bundle,
    render,
)
from metron_csk.i18n.templates import text_sha256


@pytest.mark.parametrize(
    ("name", "build"),
    [("m5_reference_case", build_reference_bundle), ("m9_multiapp_bundle", build_multiapp_bundle)],
)
def test_the_committed_release_is_the_one_the_catalog_builds(name: str, build: object) -> None:
    saved = (RELEASE_DIR / f"{name}.json").read_text(encoding="utf-8")
    assert render(build()[0]) == saved, "run: python -m metron_csk.catalog_knowledge"  # type: ignore[operator]


def test_no_translation_is_older_than_its_english_text() -> None:
    bundle = build_multiapp_bundle()[0]
    entities = {e["entity_id"]: e for e in bundle["entities"]}
    stale = []
    for translation in bundle["translations"]:
        entity = entities[translation["entity_id"]]
        field = translation["field"]
        english = entity.get(field, entity["body"].get(field))
        if isinstance(english, str) and text_sha256(english) != translation["translated_from_sha"]:
            stale.append((translation["entity_id"], field))
    assert stale == []
