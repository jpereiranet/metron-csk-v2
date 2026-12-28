from __future__ import annotations

from pathlib import Path

from metron_csk.studio.docs import manifest_after, scan, split_markdown, to_rows


def _sources() -> list[dict]:
    return [{"id": "playbooks", "path": "docs", "glob": "*.md", "lang": "es"}]


def test_scan_tracks_new_changed_unchanged_and_removed(tmp_path: Path) -> None:
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "a.md").write_text("# A\n\nuno", encoding="utf-8")
    (folder / "b.md").write_text("# B\n\ndos", encoding="utf-8")
    first = scan(tmp_path, _sources(), {})
    assert [c.state for c in first] == ["new", "new"]
    manifest = manifest_after(first)

    (folder / "a.md").write_text("# A\n\nuno bis", encoding="utf-8")
    (folder / "b.md").unlink()
    (folder / "c.md").write_text("# C\n\ntres", encoding="utf-8")
    second = {c.document_id: (c.state, c.revision) for c in scan(tmp_path, _sources(), manifest)}
    assert second == {
        "DOC-playbooks-a": ("changed", 2),
        "DOC-playbooks-c": ("new", 1),
        "DOC-playbooks-b": ("removed", 1),
    }


def test_split_markdown_ignores_headings_in_code_and_deduplicates_anchors() -> None:
    text = "intro\n## Paso\nuno\n```\n# no es título\n```\n## Paso\ndos\n"
    assert [a for a, _, _ in split_markdown(text)] == ["introduction", "paso", "paso_2"]


def test_chunk_ids_change_with_the_revision(tmp_path: Path) -> None:
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "a.md").write_text("# A\n\nuno", encoding="utf-8")
    first = scan(tmp_path, _sources(), {})
    _, chunks_v1 = to_rows(first[0])
    (folder / "a.md").write_text("# A\n\notro", encoding="utf-8")
    _, chunks_v2 = to_rows(scan(tmp_path, _sources(), manifest_after(first))[0])
    assert chunks_v1[0]["chunk_id"] != chunks_v2[0]["chunk_id"]


def test_split_markdown_takes_the_anchor_written_in_the_heading() -> None:
    text = "## Granularity: how {#computation}\nuno\n## Otra {#computation}\ndos\n## Computation\ntres\n"
    assert [(a, h) for a, h, _ in split_markdown(text)] == [
        ("computation", "Granularity: how"),
        ("computation_2", "Otra"),
        ("computation_3", "Computation"),
    ]


def test_split_markdown_writes_a_hyphenated_anchor_in_snake_case() -> None:
    text = "## Velo y reflejo {#velo-y-reflejo}\n\ntexto\n"
    assert [(a, h) for a, h, _ in split_markdown(text)] == [("velo_y_reflejo", "Velo y reflejo")]
