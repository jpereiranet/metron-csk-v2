"""``csk_report_outcome`` on the in-memory engine (ADR 0016); needs neither the API nor a database."""

from __future__ import annotations

import pytest


def test_an_agent_reports_the_outcome_of_its_own_plan_once() -> None:
    """ADR 0016: only a plan of the session, only its steps, only once, and nothing if invalid."""
    import json
    from pathlib import Path

    from metron_csk.engine import InMemoryBundleBackend, MetronEngine
    from metron_csk.store.exposure import ExposureContext

    root = Path(__file__).resolve().parents[1]
    bundle = json.loads((root / "knowledge/releases/m9_multiapp_bundle.json").read_text(encoding="utf-8"))
    backend = InMemoryBundleBackend(bundle)
    engine = MetronEngine(backend)
    opened = engine.open_session(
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
    )
    sid = opened["session_id"]
    plan = engine.plan(sid, "MTH-000001")
    first = plan["steps"][0]

    with pytest.raises(ValueError, match="not part of plan"):
        engine.report_outcome(sid, "completed", steps=[{"step_id": "nope"}])
    with pytest.raises(ValueError, match="final_status"):
        engine.report_outcome(sid, "done")
    with pytest.raises(KeyError):
        engine.report_outcome(sid, "completed", plan_id="other")
    assert backend.runtime_rows == []

    run = {"step_id": first["step_id"], "tool_name": first["tool_names"][0]}
    done = engine.report_outcome(sid, "abandoned", steps=[run, run], quality={"mean_de00": 1.5})
    assert done["step_runs"] == 2
    (rows,) = backend.runtime_rows
    assert [s.attempt for s in rows.step_runs] == [1, 2]
    assert rows.outcomes[0].plan_id == plan["plan_id"]
    with pytest.raises(ValueError, match="already reported"):
        engine.report_outcome(sid, "completed")
