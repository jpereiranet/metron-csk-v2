"""The G0 evaluation passes, and it notices when the behaviour it protects changes."""

from __future__ import annotations

from benchmarks.goal_suite import load_bundle, run_goal_suite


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
