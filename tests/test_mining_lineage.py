"""Runs of different tools are one process when a file written by one is read by another."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from metron_csk.mining import ingest_trace_events, segment_episodes
from metron_csk.mining.lineage import chain_runs, find_packages

PROFILE = hashlib.sha256(b"profile").hexdigest()
IMAGE = hashlib.sha256(b"image").hexdigest()


def _record(name: str, second: int, **attributes: str) -> dict:
    return {
        "eventName": name,
        "timeUnixNano": str(1_800_000_000_000_000_000 + second * 1_000_000_000),
        "attributes": [
            {"key": key.replace("__", "."), "value": {"stringValue": value}}
            for key, value in attributes.items()
        ],
    }


def _package(root: Path, app: str, run: str, operations: list[tuple[int, str]], files: list[tuple]) -> None:
    """A console with the given ``(second, operation)`` and ``(second, role, sha256)``."""
    start = min([second for second, *_ in [*operations, *files]], default=0)
    records = [_record("metron.run.started", start, metron__run__id=run)]
    for second, operation in operations:
        records.append(_record(f"{operation}.started", second, metron__operation__name=operation))
        records.append(
            _record(
                f"{operation}.finished",
                second,
                metron__operation__name=operation,
                metron__operation__outcome="success",
            )
        )
    records += [
        _record("file", second, metron__file__role=role, metron__file__sha256=sha, metron__file__name="f")
        for second, role, sha in files
    ]
    folder = root / run
    folder.mkdir(parents=True)
    resource = {"attributes": [{"key": "service.name", "value": {"stringValue": app}}]}
    line = {"resourceLogs": [{"resource": resource, "scopeLogs": [{"logRecords": records}]}]}
    (folder / "console.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")


def test_a_profile_made_in_one_tool_and_used_in_another_is_one_flow(tmp_path: Path) -> None:
    _package(
        tmp_path,
        "camera_calibration",
        "cam",
        [(1, "camera_calibration.raw.load"), (2, "camera_calibration.profile.export")],
        [(3, "output", PROFILE)],
    )
    _package(
        tmp_path,
        "raw_machine",
        "raw",
        [(5, "raw_machine.image.export")],
        [(4, "input", PROFILE), (6, "output", IMAGE)],
    )
    _package(tmp_path, "fusion", "fus", [(8, "fusion.asset.import")], [(7, "input", IMAGE)])
    _package(tmp_path, "fusion", "other", [(9, "fusion.asset.import")], [(9, "input", "0" * 64)])

    packages, issues = find_packages([tmp_path])
    assert issues == []
    chained, alone = sorted(chain_runs(packages), key=lambda f: -len(f.runs))
    assert [r.run_id for r in alone.runs] == ["other"]
    assert chained.applications == ("camera_calibration", "raw_machine", "fusion")
    assert [(link.producer, link.consumer) for link in chained.links] == [("cam", "raw"), ("raw", "fus")]
    assert not chained.verified  # bare consoles carry no checksums

    events = ingest_trace_events(chained.events())
    assert [e.operation_id for e in events] == [
        "camera_calibration.raw.load",
        "camera_calibration.profile.export",
        "raw_machine.image.export",
        "fusion.asset.import",
    ]
    (episode,) = segment_episodes(events)
    # Episodes keep the steps with a Metron tool; only camera_calibration declares capabilities today.
    assert [s.tool for s in episode.steps] == ["load_stage_01_image", "export_stage_09_profile"]


def test_a_file_read_before_anyone_wrote_it_is_not_a_link(tmp_path: Path) -> None:
    _package(tmp_path, "raw_machine", "first", [], [(1, "input", PROFILE)])
    _package(tmp_path, "camera_calibration", "later", [], [(2, "output", PROFILE)])
    packages, _ = find_packages([tmp_path])
    assert [len(f.runs) for f in chain_runs(packages)] == [1, 1]


def test_a_damaged_package_is_reported_and_the_rest_are_read(tmp_path: Path) -> None:
    _package(tmp_path, "fusion", "good", [], [])
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "console.jsonl").write_text("not json\n", encoding="utf-8")
    packages, issues = find_packages([tmp_path])
    assert [p.run_id for p in packages] == ["good"]
    assert len(issues) == 1 and "bad" in issues[0]
