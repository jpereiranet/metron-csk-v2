"""A document written by hand reaches production only after a person records that they reviewed it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from metron_csk.authored_documents import release_rows, review
from metron_csk.catalog_knowledge import build_reference_bundle
from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.store.exposure import ExposureContext
from metron_csk.store.validator import validate_release_bundle

ROOT = Path(__file__).resolve().parents[1]
DRAFTS = sorted((ROOT / "staging" / "analysis_cards" / "camera_calibration").glob("*.md"))


def _review(files: list[Path], folder: Path) -> list[str]:
    return review(
        files,
        app_id="camera_calibration",
        source_id="analysis_cards",
        reviewer="test reviewer",
        reviewed_at="2000-01-01T00:00:00Z",
        folder=folder,
    )


def _released(folder: Path) -> dict[str, Any]:
    bundle = build_reference_bundle()[0]
    bundle["documents"], bundle["chunks"] = release_rows(["camera_calibration"], folder)
    return bundle


def test_an_unreviewed_folder_releases_nothing(tmp_path: Path) -> None:
    assert release_rows(["camera_calibration"], tmp_path) == ([], [])


def test_reviewed_cards_are_valid_and_served_on_production(tmp_path: Path) -> None:
    assert len(_review(DRAFTS, tmp_path)) == len(DRAFTS) > 0
    bundle = _released(tmp_path)
    assert validate_release_bundle(bundle) == []

    engine = MetronEngine(InMemoryBundleBackend(bundle))
    sid = engine.open_session(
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
            channel="production",
        ),
    )["session_id"]

    read = engine.get(str(sid), "DOC-analysis_cards-neutral_tone_jumps")["document"]
    assert [s["anchor_id"] for s in read["sections"]][:2] == ["what_it_measures", "computation"]


def test_a_new_version_only_for_a_changed_text(tmp_path: Path) -> None:
    card = tmp_path / "card.md"
    card.write_text("# Card\n\n## What {#what}\n\none\n", encoding="utf-8")
    folder = tmp_path / "documents"

    assert _review([card], folder) == ["DOC-analysis_cards-card"]
    assert _review([card], folder) == []
    card.write_text("# Card\n\n## What {#what}\n\ntwo\n", encoding="utf-8")
    assert _review([card], folder) == ["DOC-analysis_cards-card"]
    assert release_rows(["camera_calibration"], folder)[0][0]["version"] == "2.0.0"
    assert release_rows(["imageqa_evo"], folder) == ([], [])


def test_a_text_edited_after_its_review_is_not_released(tmp_path: Path) -> None:
    card = tmp_path / "card.md"
    card.write_text("# Card\n\nread\n", encoding="utf-8")
    folder = tmp_path / "documents"
    _review([card], folder)
    (folder / "camera_calibration" / "analysis_cards" / "card.md").write_text("# Card\n\nedited\n", "utf-8")

    with pytest.raises(ValueError, match="review it again"):
        release_rows(["camera_calibration"], folder)
