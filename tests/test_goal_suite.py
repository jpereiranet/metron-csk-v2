"""The G0 evaluation passes, and it notices when the behaviour it protects changes."""

from __future__ import annotations

import contextlib
from typing import Any

import pytest

from benchmarks.goal_suite import load_bundle, run_goal_suite
from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.store.exposure import ExposureContext


def test_every_goal_task_passes() -> None:
    summary = run_goal_suite()
    assert {r.name: r.problems for r in summary.results if r.problems} == {}
    assert summary.false_export_count == 0


def test_a_loosened_limit_is_reported_as_false_exports() -> None:
    bundle = load_bundle()
    for entity in bundle["entities"]:
        if entity["slug"] in ("g0_mean", "g0_worst_patch"):
            entity["body"]["predicate"]["value"] = 5.0
    summary = run_goal_suite(bundle)
    assert summary.false_export_count == 2
    assert summary.tasks_passed < summary.total_tasks


def test_a_missing_method_is_reported() -> None:
    bundle = load_bundle()
    bundle["entities"] = [e for e in bundle["entities"] if e["slug"] != "mark_corners"]
    failed = [r.name for r in run_goal_suite(bundle).results if r.problems]
    assert failed == ["chart_not_found"]


def test_the_procedures_are_read_once_per_exposure_context(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = InMemoryBundleBackend(load_bundle())
    engine = MetronEngine(backend)
    reads: list[ExposureContext] = []
    list_entities = backend.list_entities

    def counting(ctx: ExposureContext, **kwargs: Any) -> list[dict[str, Any]]:
        reads.append(ctx)
        return list_entities(ctx, **kwargs)

    monkeypatch.setattr(backend, "list_entities", counting)
    contexts = [
        ExposureContext("production", ("public", "licensed"), ("core_science", "pro_calibration")),
        ExposureContext("production", ("public", "licensed"), ("core_science",)),
    ]
    for ctx in contexts:
        session = engine.open_session(
            user_subject="t",
            user_id="00000000-0000-0000-0000-000000000001",
            client_id="t",
            role="agent",
            app_id="camera_calibration",
            app_version="1",
            capability_digest=backend.capability_digest,
            exposure_ctx=ctx,
        )["session_id"]
        before = len(reads)
        for _ in range(3):
            # A context that cannot see the procedures is refused every time.
            with contextlib.suppress(ValueError):
                engine.advance(session, goal="g0_profile", event={"type": "start", "facts": {}})
        if ctx is contexts[0]:
            assert len(reads) - before == 4  # goal, method, rule and capability, once
        else:
            assert len(reads) > before  # never served from the other context
