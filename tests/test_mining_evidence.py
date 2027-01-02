"""The reader of the evidence packages the applications export.

The fixture is a run of ``camera_calibration`` over a synthetic 24-patch chart, not a real calibration.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from metron_csk.mining import ingest_trace_events, segment_episodes
from metron_csk.mining.evidence import EvidenceError, read_evidence_package
from metron_csk.mining.pipeline import _is_completed_step, _resolve_tool

PACKAGE = Path(__file__).resolve().parent / "fixtures" / "evidence" / "run"


def test_steps_are_related_by_operation_id() -> None:
    events = ingest_trace_events(PACKAGE)
    assert all(_is_completed_step(e) for e in events)
    tools = [_resolve_tool(e) for e in events]
    assert tools[0] == "load_stage_01_image"
    assert tools[-1] == "export_stage_09_profile"
    assert None not in tools
    (episode,) = segment_episodes(events)
    assert len(episode.steps) == len(events)
    assert episode.outcome == "unknown"


def test_results_files_and_delta_e_are_read() -> None:
    package = read_evidence_package(PACKAGE)
    assert package.verified
    assert package.application == "camera_calibration"
    assert {"capture", "model", "validation", "profile"} <= {r["kind"] for r in package.results}
    assert {f["role"] for f in package.files} == {"input", "output"}
    compare = next(e for e in ingest_trace_events(PACKAGE) if e.operation_id.endswith("validation.compare"))
    assert compare.metrics["validation.delta_e00.mean.linear_ccm"] > 0
    # Nothing the application did not record is made up.
    assert compare.state_before == {} and compare.state_after == {}


def test_a_changed_record_is_rejected(tmp_path: Path) -> None:
    copy = tmp_path / "run"
    shutil.copytree(PACKAGE, copy)
    with (copy / "console.jsonl").open("ab") as console:
        console.write(b"\n")
    with pytest.raises(EvidenceError, match="checksum"):
        read_evidence_package(copy)
    (copy / "checksums.sha256").unlink()
    assert not read_evidence_package(copy).verified
