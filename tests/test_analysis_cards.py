"""The draft analysis cards reach an agent on demand, as documents, and only where drafts are allowed."""

from __future__ import annotations

from pathlib import Path

import pytest

from metron_csk.catalog_knowledge import build_reference_bundle
from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.store.exposure import ExposureContext
from metron_csk.studio import docs

ROOT = Path(__file__).resolve().parents[1]
CARDS = ROOT / "staging" / "analysis_cards" / "camera_calibration"
SOURCE = {"id": "analysis_cards", "path": str(CARDS), "lang": "en", "product_modules": ["core_science"]}


@pytest.fixture(scope="module")
def engine() -> MetronEngine:
    bundle = build_reference_bundle()[0]
    bundle["documents"], bundle["chunks"] = [], []
    for change in docs.scan(ROOT, [SOURCE], {}):
        document, chunks = docs.to_rows(change)
        # Not reviewed: ``to_rows`` is written for watched playbooks, which are approved on publication.
        document["status"], document["frontmatter"]["approval"] = "draft", None
        bundle["documents"].append(document)
        bundle["chunks"].extend(chunks)
    return MetronEngine(InMemoryBundleBackend(bundle))


def _open(engine: MetronEngine, *, drafts: bool) -> str:
    return str(
        engine.open_session(
            user_subject="u",
            user_id="u",
            client_id="c",
            role="admin",
            app_id="camera_calibration",
            app_version="0.1.0",
            capability_digest="",
            exposure_ctx=ExposureContext(
                allowed_visibilities=("public", "licensed"),
                allowed_modules=("core_science",),
                include_drafts=drafts,
            ),
        )["session_id"]
    )


def _document_id(card: Path) -> str:
    return f"DOC-analysis_cards-{docs.slugify(card.stem)}"


@pytest.mark.parametrize("card", sorted(CARDS.glob("*.md")), ids=lambda p: p.stem)
def test_a_card_is_found_by_its_title_and_read_whole(engine: MetronEngine, card: Path) -> None:
    title = card.read_text(encoding="utf-8").splitlines()[0].removeprefix("# ")
    sid = _open(engine, drafts=True)

    hits = engine.lookup(sid, f"{title}: what it measures", kind="passage")["passages"]
    assert _document_id(card) in {h["document_id"] for h in hits}

    read = engine.get(sid, _document_id(card))["document"]
    assert len(read["sections"]) == 8


def test_a_draft_card_is_not_served_without_drafts(engine: MetronEngine) -> None:
    sid = _open(engine, drafts=False)
    assert engine.lookup(sid, "granularity", kind="passage")["passages"] == []
    with pytest.raises(LookupError):
        engine.get(sid, "DOC-analysis_cards-granularity")
