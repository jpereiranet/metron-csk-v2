"""Regression: a real GUI trace was mined as 18 looping steps, including an export that never happened."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pytest

from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.mining import mine_candidate_method
from metron_csk.studio import __main__ as studio

FIXTURE = Path(__file__).resolve().parent / "fixtures/traces/camera_calibration_gui_session.jsonl"

PERFORMED = [
    "load_stage_01_image",
    "detect_stage_02_target",
    "confirm_stage_02_target",
    "load_stage_03_cgats",
    "run_stage_04_sampling",
    "run_stage_05_uniformity",
    "prepare_stage_05_06_dataset",
    "fit_and_compare_stage_07_models",
    "run_stage_08_validation",
    "generate_calibration_manifest",
]


def _mine(events: Any) -> list[str]:
    vocab, _ = load_vocabulary_yaml(studio.VOCAB)
    entities = studio.ingest_manifest(json.loads(studio.APP_MANIFEST.read_text(encoding="utf-8")), vocab)
    caps = {e["body"]["tool_name"]: e["entity_id"] for e in entities if e["kind"] == "capability"}
    method, _ = mine_candidate_method(events, cap_by_tool=caps, vocab=vocab)
    return [s["step_id"].split("_", 2)[2] for s in method["body"]["steps"]]


def test_gui_trace_yields_exactly_the_performed_procedure() -> None:
    assert _mine(FIXTURE) == PERFORMED


@pytest.mark.parametrize(
    "event",
    [
        {"event_type": "configuration.committed", "module_id": "profiles"},
        {"event_type": "artifact.generated", "module_id": "models"},
        {"event_type": "operation.started", "operation_id": "camera_calibration.profile.export"},
        {
            "event_type": "operation.completed",
            "operation_id": "camera_calibration.profile.export",
            "outcome": {"execution_status": "failed"},
        },
        {
            "event_type": "operation.completed",
            "operation_id": "camera_calibration.something.new",
            "module_id": "profiles",
        },
    ],
    ids=["ui-setting", "artifact", "started-only", "failed", "unknown-operation"],
)
def test_events_that_are_not_a_completed_step_are_ignored(event: dict[str, Any]) -> None:
    load = {"event_type": "operation.completed", "operation_id": "camera_calibration.raw.load"}
    assert _mine([load, event]) == ["load_stage_01_image"]


def test_a_retired_method_id_is_never_reused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mining = tmp_path / "mining"
    (mining / "retired").mkdir(parents=True)
    retired = {"body": {"steps": [{"step_id": "m_01_load_stage_01_image"}]}}
    (mining / "retired" / "MTH-900007.json").write_text(json.dumps(retired), encoding="utf-8")
    monkeypatch.setattr(studio, "MINING_DIR", mining)
    trace = tmp_path / "events.jsonl"
    trace.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")

    assert studio.cmd_mine(argparse.Namespace(paths=[str(trace)])) == 0
    assert [f.stem for f in mining.glob("MTH-*.json")] == ["MTH-900008"]
