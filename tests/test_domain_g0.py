"""The published G0 procedures (ADR 0019) compile and can be walked with what the application reports."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator
from metron_actor import Conductor

from metron_csk.deliberation_knowledge import add_deliberation_knowledge
from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.logic.actor import advance, start, validate_domain
from metron_csk.logic.method_compiler import CompileError, compile_domain
from metron_csk.logic.vocabulary import StateVocabulary
from metron_csk.procedure_knowledge import add_procedure_knowledge
from metron_csk.store.exposure import ExposureContext

ROOT = Path(__file__).resolve().parents[1]
PROCEDURES = ROOT / "knowledge/procedures/camera_calibration.g0.yaml"
CV = "finding.request.export_stage_09_profile.model_cv_delta_e00"
WORST = "finding.request.export_stage_09_profile.worst_patch_delta_e00"
NOMINAL = [
    "load_stage_01_image",
    "detect_stage_02_target",
    "load_stage_03_cgats",
    "run_stage_04_sampling",
    "run_stage_05_uniformity",
    "prepare_stage_05_06_dataset",
    "fit_and_compare_stage_07_models",
    "describe_export",
]


def _bundle() -> dict[str, Any]:
    """The base release plus what the prototype server adds to it."""
    path = ROOT / "knowledge/releases/m9_multiapp_bundle.json"
    bundle: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    add_deliberation_knowledge(bundle, ROOT / "knowledge")
    add_procedure_knowledge(bundle, ROOT / "knowledge")
    return bundle


BUNDLE = _bundle()
VOCAB: StateVocabulary = InMemoryBundleBackend(deepcopy(BUNDLE)).vocabulary
OWN_IDS = {str(item["entity_id"]) for item in yaml.safe_load(PROCEDURES.read_text(encoding="utf-8"))}


def _entities() -> list[dict[str, Any]]:
    return deepcopy(BUNDLE["entities"])


def _compiled(entities: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return compile_domain(entities or _entities(), VOCAB, app_id="camera_calibration", goal="g0_profile")


DOMAIN = _compiled()


class App:
    """Fake camera-calibration application."""

    def __init__(self, mean: float = 1.4, worst: float = 2.6, chart_found: bool = True) -> None:
        self.quality = {CV: mean, WORST: worst}
        self.chart_found = chart_found
        self.log: list[str] = []

    def execute(self, command: str, args: Any) -> dict[str, Any]:
        self.log.append(command)
        facts: dict[str, Any] = {
            "load_stage_01_image": {"raw_loaded": True},
            "detect_stage_02_target": {"target_geometry_confirmed": self.chart_found},
            "confirm_stage_02_target": {"target_geometry_confirmed": True},
            "load_stage_03_cgats": {"reference_loaded": True},
            "run_stage_04_sampling": {"measurements_sampled": True},
            "run_stage_05_uniformity": {"uniformity_checked": True},
            "prepare_stage_05_06_dataset": {"prepared_dataset_available": True},
            "fit_and_compare_stage_07_models": {"fitted_model_count": 6},
            "describe_export": self.quality,
            "export_stage_09_profile": {"profile_exported": True},
        }[command]
        return {"ok": True, "facts": facts}


def _decide(state: Any, event: Any) -> Any:
    if state is None:
        return start(DOMAIN, VOCAB, event["goal"], event["facts"])
    return advance(DOMAIN, VOCAB, json.loads(json.dumps(state)), event)


def _run(app: App) -> tuple[Any, Conductor]:
    conductor = Conductor(_decide, app.execute)
    return conductor.start(DOMAIN["goal"]), conductor


def test_domain_is_valid() -> None:
    assert validate_domain(DOMAIN, VOCAB) == []
    assert "observers" not in DOMAIN  # nothing is called just to look


def test_conforming_capture_runs_straight_to_export() -> None:
    app = App()
    order, _ = _run(app)
    assert order["kind"] == "done"
    assert app.log == [*NOMINAL, "export_stage_09_profile"]


@pytest.mark.parametrize(("mean", "worst"), [(2.4, 2.8), (1.5, 4.0)])
def test_over_the_reference_asks_before_exporting(mean: float, worst: float) -> None:
    app = App(mean=mean, worst=worst)
    order, conductor = _run(app)
    assert order["kind"] == "ask" and app.log == NOMINAL
    assert [c["value"] for c in order["context"]] == [mean, worst]
    assert conductor.answer(True)["kind"] == "done"
    assert app.log[-1] == "export_stage_09_profile"


def test_refusing_exports_nothing() -> None:
    app = App(mean=2.4)
    _, conductor = _run(app)
    assert conductor.answer(False)["kind"] == "failed"
    assert "export_stage_09_profile" not in app.log


def test_missing_quality_figures_never_export() -> None:
    app = App()
    app.quality = {}
    order, _ = _run(app)
    assert order["kind"] == "failed" and "export_stage_09_profile" not in app.log


def test_a_chart_not_found_is_marked_by_the_person_and_the_run_goes_on() -> None:
    app = App(chart_found=False)
    order, conductor = _run(app)
    assert order["kind"] == "ask" and order["var"] == "g0.chart_marked_by_user"
    assert conductor.answer(True)["kind"] == "done"
    assert app.log[app.log.index("detect_stage_02_target") + 1] == "confirm_stage_02_target"
    assert app.log.count("load_stage_01_image") == 1


def test_an_application_guard_pauses_the_run_without_losing_it() -> None:
    """A decision point raised by the application is an exception: resolve it, then resume."""

    class DecisionRequired(Exception):
        pass

    app = App()
    pending = [True]

    def execute(command: str, args: Any) -> Any:
        if command == "prepare_stage_05_06_dataset" and pending.pop(0) if pending else False:
            raise DecisionRequired
        return app.execute(command, args)

    conductor = Conductor(_decide, execute)
    with pytest.raises(DecisionRequired):
        conductor.start(DOMAIN["goal"])
    assert conductor.resume()["kind"] == "done"
    assert app.log == [*NOMINAL, "export_stage_09_profile"]


def test_entities_follow_the_schema() -> None:
    schema = json.loads((ROOT / "schemas/entity.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    entities = [e for e in _entities() if e["entity_id"] in OWN_IDS]
    for entity in entities:
        if entity["kind"] == "variable":
            continue
        errors = [e.message for e in validator.iter_errors(entity)]
        assert not errors, (entity["entity_id"], errors)
    rule = next(e for e in entities if e["kind"] == "rule")
    unsafe = {**rule, "body": {**rule["body"], "scope": "compliance"}}
    assert list(validator.iter_errors(unsafe)), "a declared criterion cannot support compliance"


def test_the_limits_come_from_the_rules() -> None:
    entities = _entities()
    for entity in entities:
        if entity["slug"] == "g0_worst_patch":
            entity["body"]["predicate"]["value"] = 4.0
    measure = _compiled(entities)["tasks"]["acceptable_model"]["methods"][0]
    assert measure["steps"][-1]["args"] == {
        "prefer_mean_at_most": 2.1,
        "prefer_worst_at_most": 4.0,
        "simpler_within": 0.1,
    }


def test_what_the_actor_cannot_walk_is_rejected_at_compile_time() -> None:
    entities = _entities()
    method = next(e for e in entities if e["slug"] == "sample")
    method["body"]["steps"][0]["on_fail"] = {"retry": 1}
    method["body"]["edges"] = [{"src_step": "s1", "dst_step": "s3", "edge_kind": "loop"}]
    with pytest.raises(CompileError) as error:
        _compiled(entities)
    assert "on_fail" in str(error.value) and "sequential" in str(error.value)


def test_the_server_compiles_the_domain_from_the_release() -> None:
    engine = MetronEngine(InMemoryBundleBackend(_bundle()))
    session = engine.open_session(
        user_subject="t",
        user_id="t",
        client_id="t",
        role="admin",
        app_id="camera_calibration",
        app_version="1",
        capability_digest="",
        exposure_ctx=ExposureContext(
            channel="production",
            allowed_visibilities=("public", "licensed"),
            allowed_modules=("core_science", "pro_calibration", "heritage_compliance_kaas"),
        ),
    )["session_id"]
    start_event = {"type": "start", "facts": {"raw_loaded": False}}
    first = engine.advance(session, goal="g0_profile", event=start_event)
    assert first["order"]["command"] == "load_stage_01_image"
    event = {"type": "result", "ok": True, "facts": {"raw_loaded": True}}
    second = engine.advance(session, state=first["state"], event=event)
    assert second["order"]["command"] == "detect_stage_02_target"
    with pytest.raises(ValueError):
        engine.advance(session, state={"pending": None}, event=event)


def test_a_protected_threshold_is_not_sent_to_the_application() -> None:
    entities = _entities()
    next(e for e in entities if e["slug"] == "g0_worst_patch")["exposure"] = "eval_only"
    with pytest.raises(CompileError, match="does not expose"):
        _compiled(entities)


def test_existing_capabilities_keep_their_id() -> None:
    base = json.loads((ROOT / "knowledge/releases/m9_multiapp_bundle.json").read_text(encoding="utf-8"))
    before = {e["entity_id"]: e["body"]["tool_name"] for e in base["entities"] if e["kind"] == "capability"}
    after = {e["entity_id"]: e["body"]["tool_name"] for e in BUNDLE["entities"] if e["kind"] == "capability"}
    # The base bundle is built from the same contract and registry, so publishing adds nothing.
    assert before == after
    assert "describe_export" in after.values()


def _served_run(quality: dict[str, float], answer: bool | None = None) -> tuple[Any, InMemoryBundleBackend]:
    """A whole run against the engine, as an application would drive it."""
    backend = InMemoryBundleBackend(deepcopy(BUNDLE))
    engine = MetronEngine(backend)
    session = engine.open_session(
        user_subject="t",
        user_id="t",
        client_id="t",
        role="admin",
        app_id="camera_calibration",
        app_version="1",
        capability_digest="",
        exposure_ctx=ExposureContext(
            channel="production",
            allowed_visibilities=("public", "licensed"),
            allowed_modules=("core_science", "pro_calibration"),
        ),
    )["session_id"]
    app = App()
    app.quality = quality

    def decide(state: Any, event: Any) -> Any:
        event = json.loads(json.dumps(event))
        if state is None:
            return engine.advance(session, goal=event["goal"], event=event)
        return engine.advance(session, state=json.loads(json.dumps(state)), event=event)

    conductor = Conductor(decide, app.execute)
    order = conductor.start("g0_profile")
    if answer is not None:
        order = conductor.answer(answer)
    return order, backend


def test_a_finished_run_is_recorded_once_per_method() -> None:
    order, backend = _served_run({CV: 1.2, WORST: 2.9})
    assert order["kind"] == "done"
    outcomes = [o for rows in backend.runtime_rows for o in rows.outcomes]
    assert len(outcomes) == len(backend.runtime_rows) >= 6
    assert {o.final_status for o in outcomes} == {"completed"}
    assert all(o.quality[CV] == 1.2 and o.quality[WORST] == 2.9 for o in outcomes)
    steps = [s for rows in backend.runtime_rows for s in rows.step_runs]
    assert [s.capability_id for s in steps].count("CAP-000034") == 1  # describe_export ran once
    assert all(s.args == {} and s.state_after == {} for s in steps)


def test_a_method_that_did_not_reach_its_goal_is_recorded_as_failed() -> None:
    order, backend = _served_run({CV: 2.4, WORST: 2.9}, answer=False)
    assert order["kind"] == "failed"
    statuses = [o.final_status for rows in backend.runtime_rows for o in rows.outcomes]
    assert "failed" in statuses and "completed" in statuses


def test_a_run_waiting_for_an_answer_is_not_recorded_yet() -> None:
    order, backend = _served_run({CV: 2.4, WORST: 2.9})
    assert order["kind"] == "ask" and backend.runtime_rows == []


def test_the_variables_of_the_procedures_are_public() -> None:
    """A server backed by the database declares only public variables of no product module."""
    bundle: dict[str, Any] = {"entities": []}
    add_procedure_knowledge(bundle, ROOT / "knowledge")
    variables = [e for e in bundle["entities"] if e["kind"] == "variable"]
    assert variables
    assert {e["visibility"] for e in variables} == {"public"}
    assert not any(e["product_modules"] for e in variables)

