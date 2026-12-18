"""The adapter that reads a real session directory written by the application's recorder (MP2, MP3).

The fixture is a real, redacted session (``tests/fixtures/traces/gui_session``): 76 events, 12 completed
operations, 3 decisions logged by the application. It is one session, so these tests pin what the adapter
reads, not what can be concluded about the process.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from metron_csk.mining import ingest_trace_events, operation_coverage, segment_episodes
from metron_csk.mining.deliberation_trace import parse_app_decisions
from metron_csk.mining.gui_trace import (
    fact_alignment,
    load_confirmed_aliases,
    load_session_directory,
)

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "fixtures" / "traces" / "gui_session"
ALIASES = ROOT / "knowledge" / "vocabularies" / "camera_calibration.trace_aliases.yaml"


@pytest.fixture(scope="module")
def completed():
    return [e for e in ingest_trace_events(SESSION) if e.event_type == "operation.completed"]


def test_every_completed_operation_has_the_running_session_state(completed):
    assert len(completed) == 12
    assert all(e.state_before and e.state_after for e in completed)
    # The state is the whole session's, not one module's: a later step still sees an earlier module's facts.
    last = completed[-1]
    assert last.state_before["raw_loaded"] is True
    assert last.state_before["reference_available"] is True


def test_the_effect_of_an_operation_is_the_change_between_its_two_states(completed):
    load = next(e for e in completed if e.operation_id == "camera_calibration.raw.load")
    assert load.state_before["raw_loaded"] is False
    assert load.state_after["raw_loaded"] is True


def test_parameters_and_actor_are_read(completed):
    cgats = next(e for e in completed if e.operation_id == "camera_calibration.cgats.load")
    assert {"illuminant", "observer", "xyz_scale"} <= set(cgats.arguments)
    assert cgats.actor_type == "human"


def test_application_decisions_attach_to_the_operation_that_follows(completed):
    by_type = {d.decision_type: e for e in completed for d in e.app_decisions}
    assert set(by_type) == {"uniformity_compensation", "cv_model_recommendation", "final_model_selection"}
    assert by_type["uniformity_compensation"].operation_id.endswith("dataset.prepare")
    advisor = next(
        d for e in completed for d in e.app_decisions if d.decision_type == "uniformity_compensation"
    )
    assert advisor.decision_maker_type == "deterministic_advisor"


def test_malformed_application_decisions_are_reported_not_dropped_silently():
    records, problems = parse_app_decisions([{"decision_type": "x"}, {"decision_id": "D", "alternatives": 3}])
    assert records == []
    assert len(problems) == 2


def test_the_session_is_one_episode_with_the_tools_in_order(completed):
    episodes = segment_episodes(ingest_trace_events(SESSION))
    assert len(episodes) == 1
    assert episodes[0].tools[0] == "load_stage_01_image"
    assert episodes[0].tools[-1] == "generate_calibration_manifest"


def test_the_session_declares_no_goal_outcome():
    """The recorder does not say whether the goal was reached; the miner must not invent it."""
    (episode,) = segment_episodes(ingest_trace_events(SESSION))
    assert episode.outcome == "unknown"


def test_operations_resolve_only_through_the_legacy_table_until_the_application_exports_ids():
    cov = operation_coverage(ingest_trace_events(SESSION), {})
    assert not cov.from_manifest
    assert not cov.unresolved
    assert "camera_calibration.raw.load" in cov.legacy_only


def test_a_directory_is_read_like_the_events_it_holds():
    assert len(load_session_directory(SESSION)) == 76


def test_fact_alignment_reports_what_the_application_does_not_provide():
    from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml

    vocab, _ = load_vocabulary_yaml(
        ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml"
    )
    plain = fact_alignment(SESSION, vocab, expected={"raw_loaded", "target_detected", "reference_loaded"})
    assert "raw_loaded" in plain.aligned
    assert set(plain.never_observed) == {"target_detected", "reference_loaded"}
    assert plain.coverage < 0.5  # most of what the application records has no Metron variable yet


def test_only_confirmed_aliases_are_applied():
    doc = yaml.safe_load(ALIASES.read_text(encoding="utf-8"))
    assert doc["aliases"], "the proposals are the point of the file"
    assert {a["status"] for a in doc["aliases"]} == {"proposed"}
    assert load_confirmed_aliases(ALIASES) == {}


def test_a_confirmed_alias_provides_the_variable(tmp_path):
    from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml

    vocab, _ = load_vocabulary_yaml(
        ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml"
    )
    file = tmp_path / "aliases.yaml"
    file.write_text(
        yaml.safe_dump(
            {
                "aliases": [
                    {
                        "fact": "patch_measurements_available",
                        "var": "measurements_sampled",
                        "status": "confirmed",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    aliases = load_confirmed_aliases(file)
    events = [e for e in ingest_trace_events(SESSION) if e.event_type == "operation.completed"]
    assert "measurements_sampled" not in events[-1].state_after  # not without the alias
    aligned = fact_alignment(SESSION, vocab, aliases=aliases, expected={"measurements_sampled"})
    assert aligned.aliased == {"patch_measurements_available": "measurements_sampled"}
    assert aligned.never_observed == ()
    with_alias = load_session_directory(SESSION, aliases=aliases)
    done = [e for e in with_alias if e["event_type"] == "operation.completed"]
    assert done[-1]["state_after"]["measurements_sampled"] is True


def test_an_outcome_on_the_start_event_does_not_split_the_step_that_reaches_the_goal():
    """Regression: the application once repeated the outcome on ``operation.started`` too."""
    from metron_csk.mining.pipeline import TraceStepEvent

    def ev(seq: int, kind: str, tool: str, outcome: str | None) -> TraceStepEvent:
        return TraceStepEvent(
            session_id="S",
            sequence=seq,
            event_type=kind,
            operation_id=tool,
            module_id="profiles",
            tool_name=tool,
            plan_id=None,
            outcome=None,
            state_before={},
            state_after={},
            goal_id="app.goal",
            goal_outcome=outcome,
        )

    events = [
        ev(1, "operation.started", "load_stage_01_image", None),
        ev(2, "operation.completed", "load_stage_01_image", None),
        ev(3, "operation.started", "export_stage_09_profile", "success"),
        ev(4, "operation.completed", "export_stage_09_profile", "success"),
    ]
    (episode,) = segment_episodes(events)
    assert episode.tools == ("load_stage_01_image", "export_stage_09_profile")
    assert episode.outcome == "success"


def test_mine_corpus_reads_a_session_directory_through_the_adapter():
    """Regression: the directory was reduced to its ``events.jsonl`` and mined with no state at all."""
    from metron_csk.studio.__main__ import _trace_files

    assert _trace_files([str(SESSION)]) == [SESSION]
    assert _trace_files([str(SESSION.parent / "gui_session")]) == [SESSION]


def test_an_application_goal_maps_to_the_metron_goal_of_its_workflow_mode():
    """Regression: the application's own goal id left the miner with no episode for the Metron goal."""
    from dataclasses import replace

    from metron_csk.mining import ingest_trace_events, segment_episodes
    from metron_csk.mining.goals import GoalAlias, map_episode_goals

    (episode,) = segment_episodes(ingest_trace_events(SESSION))
    declared = replace(episode, goal_id="app.create_profile")
    mode = declared.steps[-1].event.state_after.get("workflow_mode")

    matching = GoalAlias("app.create_profile", "GOL-000001", mode)
    other = GoalAlias("app.create_profile", "GOL-000002", "OTHER_MODE")
    assert map_episode_goals([declared], [other, matching])[0].goal_id == "GOL-000001"
    assert map_episode_goals([declared], [other])[0].goal_id == "app.create_profile"


def test_publishing_adds_the_vocabulary_variables_the_base_release_lacks():
    """Regression: a method using a newly added variable made the release bundle invalid."""
    from metron_csk.studio.__main__ import add_missing_state_variables

    old = {"entity_id": "VAR-000001", "body": {"var_name": "gui_attached"}, "summary": "base"}
    bundle = {"entities": [old]}
    vocabulary = [{**old, "summary": "vocabulary"}, {"entity_id": "VAR-000060", "body": {}}]

    assert add_missing_state_variables(bundle, vocabulary) == 1
    assert [e["entity_id"] for e in bundle["entities"]] == ["VAR-000001", "VAR-000060"]
    assert bundle["entities"][0]["summary"] == "base"
