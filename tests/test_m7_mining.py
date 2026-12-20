"""Tests for M7 trace mining (M0-M10), agent-executable gate, K5 stats, and v1 regression."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from metron_csk.capabilities.manifest import ingest_manifest
from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.mining import (
    K5ConfidenceTracker,
    check_agent_executable_gate,
    mine_candidate_method,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = REPO_ROOT / "knowledge" / "contracts" / "camera_calibration.manifest.json"
VOCAB_PATH = REPO_ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml"
V1_TRACE_PATH = Path(
    r"c:\Users\jose\PycharmProjects\GITHUB\metron-csk\workspace\sources\internal_lab\SES-6d33d2e0ff18\bf6f0e0142e5895f\canonical\events.jsonl"
)


def _cap_map_and_vocab():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    vocab, _ = load_vocabulary_yaml(VOCAB_PATH)
    caps = ingest_manifest(manifest, vocab)
    cap_by_tool = {
        e["body"]["tool_name"]: e["entity_id"] for e in caps if e["kind"] == "capability"
    }
    return cap_by_tool, vocab


def test_mine_candidate_method_from_mcp_agent_trace() -> None:
    cap_by_tool, vocab = _cap_map_and_vocab()
    events = [
        {
            "sequence": 1,
            "session_id": "SES-AGENT-01",
            "event_type": "operation.completed",
            "module_id": "01",
            "operation": "camera_calibration.mcp.load_stage_01_image",
            "extensions": {
                "csk_m7": {
                    "origin": "mcp_agent",
                    "tool_name": "load_stage_01_image",
                    "goal_id": "GOL-000001",
                    "plan_id": "PLN-001",
                }
            },
            "state_before": {"raw_loaded": False},
            "state_after": {"raw_loaded": True, "workflow_mode": "RAW_TO_DCP"},
        },
        {
            "sequence": 2,
            "session_id": "SES-AGENT-01",
            "event_type": "operation.completed",
            "module_id": "02",
            "operation": "camera_calibration.mcp.detect_stage_02_target",
            "extensions": {"csk_m7": {"origin": "mcp_agent", "tool_name": "detect_stage_02_target"}},
        },
        {
            "sequence": 3,
            "session_id": "SES-AGENT-01",
            "event_type": "operation.completed",
            "module_id": "02",
            "operation": "camera_calibration.mcp.confirm_stage_02_target",
            "extensions": {"csk_m7": {"origin": "mcp_agent", "tool_name": "confirm_stage_02_target"}},
        },
        {
            "sequence": 4,
            "session_id": "SES-AGENT-01",
            "event_type": "operation.completed",
            "module_id": "03",
            "operation": "camera_calibration.mcp.load_stage_03_cgats",
            "extensions": {"csk_m7": {"origin": "mcp_agent", "tool_name": "load_stage_03_cgats"}},
        },
        {
            "sequence": 5,
            "session_id": "SES-AGENT-01",
            "event_type": "operation.completed",
            "module_id": "04",
            "operation": "camera_calibration.mcp.run_stage_04_sampling",
            "extensions": {"csk_m7": {"origin": "mcp_agent", "tool_name": "run_stage_04_sampling"}},
        },
    ]
    method, verdict = mine_candidate_method(events, cap_by_tool=cap_by_tool, vocab=vocab)
    assert method["body"]["origin"] == "mined"
    assert len(method["body"]["steps"]) == 5
    assert verdict.passed is True
    assert verdict.simulation is not None
    assert verdict.simulation.completed is True


def test_agent_executable_gate_rejects_unknown_capability() -> None:
    cap_by_tool, vocab = _cap_map_and_vocab()
    bad_method = {
        "entity_id": "MTH-999999",
        "body": {
            "steps": [
                {
                    "step_id": "s1",
                    "step_kind": "capability",
                    "capability_any_of": ["CAP-999999"],
                    "effects": [],
                }
            ]
        },
    }
    verdict = check_agent_executable_gate(
        bad_method, known_cap_ids=set(cap_by_tool.values()), vocab=vocab
    )
    assert verdict.passed is False
    assert any("CAP-999999" in r for r in verdict.reasons)


def test_k5_confidence_tracker_ingests_agent_traces() -> None:
    tracker = K5ConfidenceTracker()
    for i in range(6):
        tracker.ingest_agent_trace(
            {
                "plan_id": f"PLN-{i}",
                "method_id": "MTH-000001",
                "completed": True,
                "duration_ms": 1200 + i * 10,
            }
        )
    stats = tracker.compute_stats("MTH-000001")
    assert stats.runs == 6
    assert stats.success_rate == 1.0
    assert stats.confidence_tier in {"medium", "high"}
    assert stats.wilson_lower_bound > 0.5


def test_v1_sample_trace_regression_if_present() -> None:
    if not V1_TRACE_PATH.exists():
        pytest.skip("Legacy v1 sample trace not present on this machine")
    cap_by_tool, vocab = _cap_map_and_vocab()
    method, verdict = mine_candidate_method(
        V1_TRACE_PATH, cap_by_tool=cap_by_tool, vocab=vocab
    )
    assert len(method["body"]["steps"]) >= 4
    assert verdict.passed is True
    assert verdict.simulation is not None
    assert verdict.simulation.completed is True
