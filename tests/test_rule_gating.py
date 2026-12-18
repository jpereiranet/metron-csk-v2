"""Each safety rule gates only its own steps (ADR 0017); needs neither the API nor a database."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.rule_gating import apply_rule_gating
from metron_csk.store.exposure import ExposureContext

ROOT = Path(__file__).resolve().parents[1]
VOCAB, _ = load_vocabulary_yaml(ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml")


def _bundle() -> dict[str, Any]:
    path = ROOT / "knowledge" / "releases" / "m9_multiapp_bundle.json"
    bundle: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    apply_rule_gating(bundle, ROOT / "knowledge" / "rules", VOCAB)
    return bundle


def test_a_rule_blocks_only_the_steps_it_gates() -> None:
    """Regression: loading the RAW was blocked for data that only exists after sampling."""
    engine = MetronEngine(InMemoryBundleBackend(_bundle()))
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
            allowed_modules=("core_science", "pro_calibration"),
            include_drafts=True,
        ),
    )["session_id"]
    plan = engine.plan(sid, "MTH-000001")
    step = {st["tool_names"][0]: st["step_id"] for st in plan["steps"]}
    engine.observe(sid, {"raw_loaded": True, "workflow_mode": "RAW_TO_DCP", "capture_count": 0})

    def blocking(tool: str) -> set[str]:
        res = engine.check_step(sid, step[tool])
        return {r["rule_id"] for r in res["blocking_rules"]}

    assert blocking("load_stage_01_image") == set()
    assert blocking("prepare_stage_05_06_dataset") == {"RUL-000001", "RUL-000005"}
    assert blocking("export_stage_09_profile") == set()
    # A step the plan does not have is checked against everything.
    assert "RUL-000005" in {r["rule_id"] for r in engine.check_step(sid, "nope")["blocking_rules"]}

    engine.observe(sid, {"saturated": False, "kish_effective_sample_size": 24.0})
    assert blocking("prepare_stage_05_06_dataset") == set()


def test_gating_refuses_a_tool_the_release_does_not_have(tmp_path: Path) -> None:
    (tmp_path / "x.gating.yaml").write_text(
        'rules:\n  - {id: RUL-000001, version: "1.1.0", applies_before: [no_such_tool]}\n', encoding="utf-8"
    )
    with pytest.raises(ValueError, match="known tools"):
        apply_rule_gating(_bundle(), tmp_path, VOCAB)
