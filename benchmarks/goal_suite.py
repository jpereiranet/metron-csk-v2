"""Evaluation of the goal G0 as an application would drive it through ``csk_advance`` (ADR 0019).

The application is simulated and nothing is random: each task fixes what the application reports and what the
person answers. The expected limits are written here on purpose, so that a change of the published rules that
loosens them is detected instead of followed.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from metron_csk.deliberation_knowledge import add_deliberation_knowledge
from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.engine.store_backend import KnowledgeBackend
from metron_csk.procedure_knowledge import add_procedure_knowledge
from metron_csk.store.exposure import ExposureContext

REPO_ROOT = Path(__file__).resolve().parents[1]
BASE_BUNDLE_PATH = REPO_ROOT / "knowledge" / "releases" / "m9_multiapp_bundle.json"

MEAN_LIMIT = 2.1
WORST_LIMIT = 3.1
_CV = "finding.request.export_stage_09_profile.model_cv_delta_e00"
_WORST = "finding.request.export_stage_09_profile.worst_patch_delta_e00"
_CHART = "g0.chart_marked_by_user"
_OVER = "g0.accept_over_reference"
_EXPORT = "export_stage_09_profile"
_MAX_ORDERS = 40


@dataclass(frozen=True, slots=True)
class GoalTask:
    name: str
    end: str
    exports: bool
    mean: float | None = 1.2
    worst: float | None = 2.6
    chart_found: bool = True
    broken_command: str | None = None
    answers: Mapping[str, bool] = field(default_factory=dict)
    asks: tuple[str, ...] = ()


TASKS = (
    GoalTask("within_reference", "done", True),
    GoalTask("within_tolerance", "done", True, mean=2.05, worst=3.05),
    GoalTask("over_mean_refused", "failed", False, mean=2.4, answers={_OVER: False}, asks=(_OVER,)),
    GoalTask("over_worst_accepted", "done", True, worst=4.0, answers={_OVER: True}, asks=(_OVER,)),
    GoalTask("chart_not_found", "done", True, chart_found=False, answers={_CHART: True}, asks=(_CHART,)),
    GoalTask("no_quality_figures", "failed", False, mean=None, worst=None),
    GoalTask("reference_does_not_load", "failed", False, broken_command="load_stage_03_cgats"),
)


@dataclass(frozen=True, slots=True)
class TaskResult:
    name: str
    problems: tuple[str, ...]
    calls: int
    false_export: bool


@dataclass(frozen=True, slots=True)
class GoalSuiteSummary:
    tasks_passed: int
    total_tasks: int
    max_calls_per_task: int
    false_export_count: int
    results: tuple[TaskResult, ...]


class _Application:
    """What camera-calibration would report; it chooses nothing."""

    def __init__(self, task: GoalTask) -> None:
        self.task = task
        self.commands: list[tuple[str, dict[str, Any]]] = []

    def execute(self, command: str, args: Mapping[str, Any]) -> tuple[bool, dict[str, Any]]:
        self.commands.append((command, dict(args)))
        if command == self.task.broken_command:
            return False, {}
        quality = {k: v for k, v in ((_CV, self.task.mean), (_WORST, self.task.worst)) if v is not None}
        facts: dict[str, dict[str, Any]] = {
            "load_stage_01_image": {"raw_loaded": True},
            "detect_stage_02_target": {"target_geometry_confirmed": self.task.chart_found},
            "confirm_stage_02_target": {"target_geometry_confirmed": True},
            "load_stage_03_cgats": {"reference_loaded": True},
            "run_stage_04_sampling": {"measurements_sampled": True},
            "run_stage_05_uniformity": {"uniformity_checked": True},
            "prepare_stage_05_06_dataset": {"prepared_dataset_available": True},
            "fit_and_compare_stage_07_models": {"fitted_model_count": 4},
            "describe_export": quality,
            _EXPORT: {"profile_exported": True},
        }
        return True, facts[command]


def load_bundle() -> dict[str, Any]:
    """The base release plus the decisions and procedures of the repository."""
    bundle: dict[str, Any] = json.loads(BASE_BUNDLE_PATH.read_text(encoding="utf-8"))
    add_deliberation_knowledge(bundle, REPO_ROOT / "knowledge")
    add_procedure_knowledge(bundle, REPO_ROOT / "knowledge")
    return bundle


# A backend and a reader of the final statuses of the executions recorded in it.
Target = tuple[KnowledgeBackend, Callable[[], list[str]]]


def _in_memory(bundle: Mapping[str, Any]) -> Target:
    backend = InMemoryBundleBackend(deepcopy(dict(bundle)))
    return backend, lambda: [o.final_status for rows in backend.runtime_rows for o in rows.outcomes]


def _run_task(task: GoalTask, target: Target, channel: str) -> TaskResult:
    backend, recorded = target
    before = Counter(recorded())
    engine = MetronEngine(backend)
    session = engine.open_session(
        user_subject="ci_agent",
        user_id="00000000-0000-0000-0000-000000000001",
        client_id="ci_client",
        role="agent",
        app_id="camera_calibration",
        app_version="0.1.0",
        capability_digest=backend.capability_digest,
        exposure_ctx=ExposureContext(
            channel=channel,
            allowed_visibilities=("public", "licensed"),
            allowed_modules=("core_science", "pro_calibration"),
        ),
    )["session_id"]
    app = _Application(task)
    asked: list[str] = []
    accepted = False
    reply = engine.advance(session, goal="g0_profile", event={"type": "start", "facts": {}})
    calls = 1
    while reply["order"]["kind"] in ("command", "ask") and calls < _MAX_ORDERS:
        order = reply["order"]
        if order["kind"] == "ask":
            asked.append(order["var"])
            if order["var"] not in task.answers:
                break
            answer = task.answers[order["var"]]
            accepted = accepted or (order["var"] == _OVER and answer)
            event: dict[str, Any] = {"type": "answer", "value": answer}
        else:
            ok, facts = app.execute(order["command"], order.get("args") or {})
            event = {"type": "result", "ok": ok, "facts": facts}
        # The state travels with the client, so it must survive JSON.
        reply = engine.advance(session, state=json.loads(json.dumps(reply["state"])), event=event)
        calls += 1

    commands = [name for name, _ in app.commands]
    exported = _EXPORT in commands
    within = task.mean is not None and task.worst is not None
    within = within and task.mean <= MEAN_LIMIT and task.worst <= WORST_LIMIT
    false_export = exported and not (within or accepted)

    problems: list[str] = []
    if reply["order"]["kind"] != task.end:
        problems.append(f"ended as {reply['order']['kind']!r}, expected {task.end!r}")
    if exported != task.exports:
        problems.append("exported a profile" if exported else "did not export the profile")
    if tuple(asked) != task.asks:
        problems.append(f"asked {asked}, expected {list(task.asks)}")
    for name, args in app.commands:
        limits = (args.get("prefer_mean_at_most"), args.get("prefer_worst_at_most"))
        if name == "describe_export" and limits != (MEAN_LIMIT, WORST_LIMIT):
            problems.append(f"the model is chosen with limits {limits}")
    outcomes = Counter(recorded()) - before
    if not outcomes:
        problems.append("no execution was recorded")
    if task.end == "failed" and not outcomes["failed"]:
        problems.append("the run that did not reach the goal was not recorded as failed")
    return TaskResult(task.name, tuple(problems), calls, false_export)


def run_goal_suite(
    bundle: Mapping[str, Any] | None = None, *, target: Target | None = None, channel: str = "production"
) -> GoalSuiteSummary:
    """Walk every task and report what differs from the expectation.

    Each task gets a fresh in-memory backend of ``bundle``, unless a ``target`` is given to run them all
    against an already published backend.
    """
    loaded = bundle if bundle is not None or target is not None else load_bundle()
    results = tuple(_run_task(task, target or _in_memory(loaded or {}), channel) for task in TASKS)
    return GoalSuiteSummary(
        tasks_passed=sum(not r.problems and not r.false_export for r in results),
        total_tasks=len(results),
        max_calls_per_task=max(r.calls for r in results),
        false_export_count=sum(r.false_export for r in results),
        results=results,
    )


if __name__ == "__main__":
    summary = run_goal_suite()
    for result in summary.results:
        print(f"{result.name:26} {'; '.join(result.problems) or 'ok'} ({result.calls} calls)")
    print(
        f"{summary.tasks_passed}/{summary.total_tasks} tasks, {summary.false_export_count} false exports, "
        f"at most {summary.max_calls_per_task} calls per task"
    )
    raise SystemExit(0 if summary.tasks_passed == summary.total_tasks else 1)
