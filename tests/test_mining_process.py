"""MP2-MP10: episodes, contracts, process discovery, decisions, quality, candidate, K5 loop, corpus, suite."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import pytest

from benchmarks.mining_corpus import FORK_THRESHOLD, FORK_VAR, GENERATE_DEFAULTS, generate
from benchmarks.mining_suite import mine_reference_candidate, run_mining_suite
from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.logic import validate_predicate_against_vocabulary
from metron_csk.mining import (
    DecisionPointSpec,
    Episode,
    K5ConfidenceTracker,
    MethodStats,
    assess_evidence,
    build_candidate,
    compare_plan_to_execution,
    contrast_with_decision_points,
    deliberation_stats,
    discover_process,
    infer_tool_contracts,
    ingest_trace_events,
    learn_branch_rules,
    overridden_decision_points,
    parameter_profile,
    pareto_front,
    promotion_decision,
    propose_revisions,
    segment_episodes,
    split_sessions,
    success_rate,
)
from metron_csk.mining.pipeline import _APP_OPERATION_TO_TOOL

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "tests" / "fixtures" / "traces" / "agent_corpus.jsonl"
VOCAB, _ = load_vocabulary_yaml(ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml")


def ev(seq: int, session: str, tool: str, **kw: Any) -> dict[str, Any]:
    ext: dict[str, Any] = {"tool_name": tool}
    for key in ("goal_id", "goal_outcome", "arguments", "effective_arguments", "deliberations", "metrics"):
        if key in kw:
            ext[key] = kw.pop(key)
    return {
        "sequence": seq,
        "session_id": session,
        "event_type": kw.pop("event_type", "operation.completed"),
        "operation": f"camera_calibration.mcp.{tool}",
        "extensions": {"csk_m7": ext},
        **kw,
    }


def episodes_of(events: list[dict[str, Any]]) -> list[Episode]:
    return segment_episodes(ingest_trace_events(events))


# --- MP3: segmentation -------------------------------------------------------------------------


def test_a_goal_change_cuts_the_session_into_two_episodes() -> None:
    eps = episodes_of(
        [
            ev(1, "S", "load_stage_01_image", goal_id="GOL-1"),
            ev(2, "S", "detect_stage_02_target"),  # inherits GOL-1
            ev(3, "S", "load_stage_03_cgats", goal_id="GOL-2"),
        ]
    )
    assert [(e.goal_id, e.tools) for e in eps] == [
        ("GOL-1", ("load_stage_01_image", "detect_stage_02_target")),
        ("GOL-2", ("load_stage_03_cgats",)),
    ]


def test_a_retry_is_one_step_and_a_failure_is_not_a_step() -> None:
    (e,) = episodes_of(
        [
            ev(1, "S", "load_stage_01_image"),
            ev(2, "S", "detect_stage_02_target", event_type="operation.failed"),
            ev(3, "S", "detect_stage_02_target"),
            ev(4, "S", "detect_stage_02_target"),
        ]
    )
    assert e.tools == ("load_stage_01_image", "detect_stage_02_target")
    assert e.failed_tools == ("detect_stage_02_target",)


def test_a_declared_outcome_closes_the_episode_and_the_next_one_starts_fresh() -> None:
    eps = episodes_of(
        [
            ev(1, "S", "load_stage_01_image", goal_outcome="abandoned"),
            ev(2, "S", "load_stage_01_image", goal_outcome="success"),
        ]
    )
    assert [e.outcome for e in eps] == ["abandoned", "success"]


def test_saving_again_after_the_goal_is_reached_is_not_a_new_episode() -> None:
    """Regression: every re-export was a one-step episode, so every step of the mined method was optional."""
    (e,) = episodes_of(
        [
            ev(1, "S", "load_stage_01_image"),
            ev(2, "S", "generate_calibration_manifest", goal_outcome="success"),
            ev(3, "S", "generate_calibration_manifest", goal_outcome="success"),
            ev(4, "S", "export_stage_09_profile", goal_outcome="success"),
        ]
    )
    assert e.tools == ("load_stage_01_image", "generate_calibration_manifest")


def test_new_work_after_the_goal_is_reached_is_still_an_episode() -> None:
    eps = episodes_of(
        [
            ev(1, "S", "export_stage_09_profile", goal_outcome="success"),
            ev(2, "S", "fit_and_compare_stage_07_models"),
            ev(3, "S", "export_stage_09_profile", goal_outcome="success"),
            ev(4, "S", "export_stage_09_profile", goal_outcome="failure"),
            ev(5, "T", "export_stage_09_profile", goal_outcome="success"),
        ]
    )
    assert [(e.session_id, len(e.steps), e.outcome) for e in eps] == [
        ("S", 1, "success"),
        ("S", 2, "success"),
        ("S", 1, "failure"),
        ("T", 1, "success"),
    ]


def test_unknown_tools_are_not_steps_when_a_manifest_is_given() -> None:
    events = ingest_trace_events([ev(1, "S", "load_stage_01_image")])
    assert segment_episodes(events, known_tools=["detect_stage_02_target"]) == []


def test_segmentation_does_not_depend_on_input_order() -> None:
    raw = [ev(i, "S", t) for i, t in enumerate(["load_stage_01_image", "detect_stage_02_target"], 1)]
    assert [e.tools for e in episodes_of(raw)] == [e.tools for e in episodes_of(raw[::-1])]


def test_every_legacy_gui_operation_maps_to_a_tool_of_the_manifest() -> None:
    manifest = json.loads(
        (ROOT / "knowledge" / "contracts" / "camera_calibration.manifest.json").read_text("utf-8")
    )
    tools = {t["tool_name"] for t in manifest["tools"]}
    missing = {v for v in _APP_OPERATION_TO_TOOL.values() if v is not None} - tools
    assert not missing, f"legacy mapping points at tools the manifest does not have: {sorted(missing)}"


# --- MP4: contracts ----------------------------------------------------------------------------


def _stateful(sessions: int, order: tuple[str, ...] = ("a", "b", "c")) -> list[Episode]:
    effects = {"a": {"raw_loaded": True}, "b": {"target_detected": True}, "c": {"measurements_sampled": True}}
    eps: list[Episode] = []
    for s in range(sessions):
        events: list[dict[str, Any]] = []
        state: dict[str, Any] = {"raw_loaded": False, "target_detected": False, "measurements_sampled": False}
        for i, name in enumerate(order, 1):
            before = dict(state)
            state = {**state, **effects[name]}
            tool = {"a": "load_stage_01_image", "b": "detect_stage_02_target", "c": "run_stage_04_sampling"}[
                name
            ]
            events.append(ev(i, f"S{s}", tool, state_before=before, state_after=dict(state)))
        eps.extend(episodes_of(events))
    return eps


def test_a_precondition_needs_the_same_value_in_every_session_and_a_producer() -> None:
    contracts = infer_tool_contracts(_stateful(4), VOCAB, min_sessions=3)
    assert contracts["detect_stage_02_target"].preconditions == {"raw_loaded": True}
    # ``x == False`` before the first tool is the starting state, not a requirement.
    assert contracts["load_stage_01_image"].preconditions == {}


def test_preconditions_are_reduced_to_a_minimal_set() -> None:
    contracts = infer_tool_contracts(_stateful(4), VOCAB, min_sessions=3)
    # sampling ran after detect, which already required raw_loaded: only the nearest fact remains
    assert contracts["run_stage_04_sampling"].preconditions == {"target_detected": True}
    assert contracts["run_stage_04_sampling"].guard == {"op": "eq", "var": "target_detected", "value": True}


def test_assumed_facts_are_not_repeated_as_preconditions() -> None:
    contracts = infer_tool_contracts(_stateful(4), VOCAB, min_sessions=3, assumed={"raw_loaded": True})
    assert contracts["detect_stage_02_target"].preconditions == {}
    assert contracts["detect_stage_02_target"].guard is None


def test_too_few_sessions_give_no_contract() -> None:
    assert infer_tool_contracts(_stateful(2), VOCAB, min_sessions=3) == {}


def test_varying_the_order_removes_a_coincidental_precondition() -> None:
    eps = _stateful(3) + _stateful(3, order=("a", "c", "b"))
    contracts = infer_tool_contracts(eps, VOCAB, min_sessions=3)
    assert "measurements_sampled" not in contracts["detect_stage_02_target"].preconditions


def _sampling_runs(*runs: tuple[str, bool, bool]) -> list[Episode]:
    """One execution per ``(session, measurements_sampled before, after)``."""
    return episodes_of(
        [
            ev(
                i,
                session,
                C if i % 2 else D,  # alternate so consecutive repetitions are not collapsed
                state_before={"measurements_sampled": before},
                state_after={"measurements_sampled": after},
            )
            for i, (session, before, after) in enumerate(runs, 1)
        ]
    )


def test_running_a_tool_again_does_not_erase_its_effect() -> None:
    """Regression: a second load found the fact already true, and the intersection of diffs dropped it."""
    events = [
        ev(
            i,
            session,
            tool,
            state_before={"reference_loaded": before},
            state_after={"reference_loaded": True},
        )
        for i, (session, tool, before) in enumerate(
            [("S0", C, False), ("S0", D, True), ("S0", C, True), ("S1", C, False), ("S2", C, False)], 1
        )
    ]
    contracts = infer_tool_contracts(episodes_of(events), VOCAB, min_sessions=3)
    assert contracts[C].effects == {"reference_loaded": True}


def test_a_change_seen_in_a_minority_of_sessions_is_not_an_effect() -> None:
    eps = _sampling_runs(("S0", False, True), ("S1", True, True), ("S2", True, True))
    contracts = infer_tool_contracts(eps, VOCAB, min_sessions=2)
    assert contracts[C].effects == {}


# --- MP5: process ------------------------------------------------------------------------------


def _traces(*seqs: tuple[str, ...]) -> list[Episode]:
    eps = []
    for i, seq in enumerate(seqs):
        eps.extend(episodes_of([ev(j, f"P{i}", t) for j, t in enumerate(seq, 1)]))
    return eps


A, B, C, D = (
    "load_stage_01_image",
    "detect_stage_02_target",
    "run_stage_04_sampling",
    "prepare_stage_05_06_dataset",
)


def test_optional_activity_and_exclusive_choice_are_found() -> None:
    m = discover_process(_traces(*([(A, B, C, D)] * 4 + [(A, C, D)] * 4)))
    assert m.mandatory == (A, C, D)
    assert m.optional == (B,)
    assert [cp.after for cp in m.choice_points] == [A]
    assert len(m.variants) == 2 and m.variants[0][1] == 4


def test_a_fork_whose_branches_all_run_is_an_ordering_not_a_choice() -> None:
    m = discover_process(_traces(*([(A, B, C, D)] * 4 + [(A, C, B, D)] * 4)))
    assert m.choice_points == ()
    assert {cp.after for cp in m.ordering_forks} >= {A}


def test_rare_noise_is_filtered_out_of_the_backbone() -> None:
    noise = "run_stage_05_uniformity"
    m = discover_process(_traces(*([(A, B, C)] * 9 + [(A, noise, B, C)])))
    assert noise not in m.backbone


def test_discovery_is_independent_of_episode_order() -> None:
    eps = _traces(*([(A, B, C, D)] * 3 + [(A, C, D)] * 3))
    assert discover_process(eps) == discover_process(list(reversed(eps)))


def test_empty_input_gives_an_empty_model() -> None:
    assert discover_process([]).episodes == 0


# --- MP6: parameters and decisions -------------------------------------------------------------


def test_a_chosen_value_is_told_apart_from_a_default() -> None:
    eps = episodes_of(
        [
            ev(
                1,
                "S1",
                "fit_and_compare_stage_07_models",
                arguments={"degree": 3},
                effective_arguments={"degree": 3, "cv_splits": 5},
            ),
            ev(
                2,
                "S2",
                "fit_and_compare_stage_07_models",
                arguments={},
                effective_arguments={"degree": 2, "cv_splits": 5},
            ),
            ev(
                3,
                "S3",
                "fit_and_compare_stage_07_models",
                arguments={"degree": 3},
                effective_arguments={"degree": 3, "cv_splits": 5},
            ),
        ]
    )
    prof = parameter_profile(eps, "fit_and_compare_stage_07_models")
    assert (prof["degree"].chosen, prof["degree"].defaulted, prof["degree"].most_chosen) == (2, 1, 3)
    assert prof["cv_splits"].chosen == 0 and prof["cv_splits"].defaulted == 3


def _fork(n_each: int = 6, noise: int = 0) -> list[Episode]:
    events: list[dict[str, Any]] = []
    for i in range(n_each * 2):
        high = i % 2 == 0
        value = 0.09 if high else 0.02
        flip = i < noise * 2 and i % 2 == 0
        second = "run_stage_05_uniformity" if high != flip else D
        sid = f"F{i}"
        events.append(ev(1, sid, C, state_after={FORK_VAR: value}))
        events.append(ev(2, sid, second, state_after={FORK_VAR: value}))
    return episodes_of(events)


def test_the_fact_that_predicts_a_fork_is_recovered_with_its_threshold() -> None:
    eps = _fork()
    model = discover_process(eps)
    (rule,) = learn_branch_rules(eps, model.choice_points)
    assert (rule.var, rule.op, rule.accuracy) == (FORK_VAR, "le", 1.0)
    assert 0.02 < rule.value < 0.09
    assert rule.when_true == D and rule.when_false == "run_stage_05_uniformity"


def test_a_fork_without_enough_samples_gets_no_rule() -> None:
    eps = _fork(n_each=2)
    assert learn_branch_rules(eps, discover_process(eps).choice_points, min_samples=6) == []


def test_a_rule_below_the_accuracy_floor_is_not_proposed() -> None:
    eps = _fork(n_each=6, noise=3)
    assert learn_branch_rules(eps, discover_process(eps).choice_points, min_accuracy=0.95) == []


def test_contrast_with_curated_decision_points() -> None:
    eps = _fork()
    rules = learn_branch_rules(eps, discover_process(eps).choice_points)

    def status(*specs: DecisionPointSpec) -> str:
        return contrast_with_decision_points(rules, specs)[0].status

    assert status() == "candidate_new"
    assert status(DecisionPointSpec("DIA-1", (D,), frozenset({"other.fact"}))) == "other_condition"
    assert status(DecisionPointSpec("DIA-2", (D,), frozenset({FORK_VAR}))) == "covered"
    assert (
        status(DecisionPointSpec("DIA-3", ("export_stage_09_profile",), frozenset({FORK_VAR})))
        == "candidate_new"
    )


def _delib(chosen: str | None, recommended: str = "declare") -> dict[str, Any]:
    return {
        "decision_id": "DIA-9",
        "decider": "user",
        "options_offered": ["declare", "assume"],
        "recommended": recommended,
        "chosen_option": chosen,
        "decided_by": "answer" if chosen else None,
        "facts": {},
    }


def test_deliberation_stats_and_overridden_recommendations() -> None:
    chosen = ["assume", "assume", "assume", "assume", "declare", None]
    eps = episodes_of([ev(1, f"D{i}", D, deliberations=[_delib(c)]) for i, c in enumerate(chosen)])
    stats = deliberation_stats(eps)["DIA-9"]
    assert (stats.occurrences, stats.resolved, stats.abandoned) == (6, 5, 1)
    assert stats.follow_rate == pytest.approx(0.2)
    assert stats.chosen == {"assume": 4, "declare": 1}
    assert overridden_decision_points({"DIA-9": stats}) == ["DIA-9"]
    assert overridden_decision_points({"DIA-9": stats}, min_comparable=10) == []


# --- MP7: quality ------------------------------------------------------------------------------


def _outcomes(n_success: int, n_fail: int = 0, prefix: str = "Q") -> list[Episode]:
    out = []
    for i in range(n_success + n_fail):
        res = "success" if i < n_success else "failure"
        out.extend(episodes_of([ev(1, f"{prefix}{i}", A, goal_outcome=res)]))
    return out


def test_the_split_is_by_session_and_stable_when_sessions_are_added() -> None:
    eps = _outcomes(40)
    train, val = split_sessions(eps)
    assert {e.session_id for e in train}.isdisjoint({e.session_id for e in val})
    _, val2 = split_sessions(eps + _outcomes(10, prefix="N"))
    assert {e.session_id for e in val} <= {e.session_id for e in val2}
    assert 0.1 < len(val) / len(eps) < 0.5


def test_success_rate_ignores_unknown_and_counts_failures() -> None:
    eps = _outcomes(3, 1) + episodes_of([ev(1, "U", A)])
    r = success_rate(eps)
    assert (r.n, r.successes, r.rate) == (4, 3, 0.75)


@pytest.mark.parametrize(
    ("train", "held", "status"),
    [
        ((0, 3), (0, 0), "insufficient"),
        ((4, 0), (3, 0), "experimental"),  # fewer than 5 successful sessions
        ((8, 1), (0, 0), "mined"),  # fit alone is not validation
        ((8, 1), (1, 1), "mined"),  # one held-out session is not enough
        ((8, 1), (2, 3), "mined"),  # held-out success is too weak
        ((8, 1), (9, 1), "validated"),
    ],
)
def test_evidence_status(train: tuple[int, int], held: tuple[int, int], status: str) -> None:
    report = assess_evidence(_outcomes(*train, prefix="T"), _outcomes(*held, prefix="H"))
    assert report.status == status
    assert report.promotable == (status in {"mined", "validated"})


def test_pareto_front_keeps_the_non_dominated_and_skips_incomparable() -> None:
    items = [
        {"id": "a", "err": 2.0, "steps": 9},
        {"id": "b", "err": 3.0, "steps": 5},
        {"id": "c", "err": 3.5, "steps": 9},  # dominated by a
        {"id": "d", "steps": 1},  # no error measured: not comparable
    ]
    front = pareto_front(items, {"err": "min", "steps": "min"})
    assert [i["id"] for i in front] == ["a", "b"]
    with pytest.raises(ValueError):
        pareto_front(items, {"err": "lowest"})


# --- MP2: the synthetic corpus -----------------------------------------------------------------


def test_the_corpus_fixture_is_exactly_what_the_generator_produces() -> None:
    regenerated = [json.dumps(e, sort_keys=True, ensure_ascii=False) for e in generate(**GENERATE_DEFAULTS)]
    assert CORPUS.read_text(encoding="utf-8").splitlines() == regenerated


def test_the_corpus_is_labelled_synthetic_and_covers_every_fate() -> None:
    events = ingest_trace_events(CORPUS)
    assert {e.origin for e in events} == {"synthetic"}
    eps = segment_episodes(events)
    assert len(eps) >= 30
    assert {e.outcome for e in eps} == {"success", "failure", "abandoned"}
    assert sum(1 for e in eps if e.outcome == "success") >= 10


def test_generation_changes_with_the_seed_and_not_with_the_run() -> None:
    assert generate(seed=1, sessions=8) == generate(seed=1, sessions=8)
    assert generate(seed=1, sessions=8) != generate(seed=2, sessions=8)


# --- MP8: candidate ----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def candidate() -> Any:
    return mine_reference_candidate()


def test_the_candidate_is_executable_and_stays_a_draft(candidate: Any) -> None:
    assert candidate.verdict.passed, candidate.verdict.reasons
    e = candidate.entity
    assert e["status"] == "draft"
    assert e["review"]["verification_level"] == "pending_visual_check"
    assert e["body"]["origin"] == "mined"


def test_guards_are_inferred_and_minimal(candidate: Any) -> None:
    steps = {s["capability_any_of"][0]: s for s in candidate.entity["body"]["steps"]}
    guards = {s["step_id"].split("_", 2)[2]: s.get("guard") for s in candidate.entity["body"]["steps"]}
    assert guards["load_stage_01_image"] is None
    assert guards["detect_stage_02_target"] == {"op": "eq", "var": "raw_loaded", "value": True}
    assert guards["fit_and_compare_stage_07_models"] == {
        "op": "eq",
        "var": "prepared_dataset_available",
        "value": True,
    }
    assert len(steps) == 11


def test_optional_steps_and_default_args_come_from_the_traces(candidate: Any) -> None:
    by_tool = {s["step_id"].split("_", 2)[2]: s for s in candidate.entity["body"]["steps"]}
    assert by_tool["run_stage_05_uniformity"]["optional"] is True
    assert by_tool["configure_stage_08b_tone_curve"]["optional"] is True
    assert "optional" not in by_tool["export_stage_09_profile"]
    assert by_tool["export_stage_09_profile"]["default_args"] == {"format": "dcp"}


def test_the_hidden_fork_becomes_a_pair_of_validated_branch_edges(candidate: Any) -> None:
    branches = [e for e in candidate.entity["body"]["edges"] if e["edge_kind"] == "branch"]
    assert len(branches) == 2
    assert {tuple(sorted(e["condition"])) for e in branches} == {("op", "value", "var"), ("arg", "op")}
    (rule,) = candidate.rules
    assert rule.var == FORK_VAR and abs(rule.value - FORK_THRESHOLD) < 0.01


def test_a_fork_that_no_fact_explains_is_reported_not_invented(candidate: Any) -> None:
    unexplained = candidate.entity["body"]["confidence"]["unexplained_choice_points"]
    assert "run_stage_08_validation" in unexplained  # the tone-curve choice is unrelated to any fact


def test_the_candidate_carries_its_evidence_and_sources(candidate: Any) -> None:
    conf = candidate.entity["body"]["confidence"]
    assert conf["evidence_status"] in {"mined", "validated"}
    assert conf["validation"]["episodes"] >= 2
    assert conf["source_episodes"] and all("#" in k for k in conf["source_episodes"])


def test_fit_alone_does_not_make_a_candidate_validated(candidate: Any) -> None:
    # The held-out sessions of the corpus include failures; the rate lower bound decides, not the fit.
    if candidate.evidence.status == "validated":
        assert candidate.evidence.validation.lower_bound >= 0.5
    else:
        assert candidate.evidence.reasons


def test_a_corpus_with_too_few_successes_is_only_experimental() -> None:
    from benchmarks.mining_suite import CORPUS as path
    from metron_csk.mining import build_candidate

    events = [e for e in ingest_trace_events(path) if e.session_id in {f"SYN-{i:03d}" for i in range(1, 9)}]
    eps = segment_episodes(events)
    c = build_candidate(
        eps,
        cap_by_tool={t: f"CAP-{i:06d}" for i, t in enumerate({s.tool for e in eps for s in e.steps}, 1)},
        vocab=VOCAB,
        goal_id="GOL-000001",
        method_id="MTH-900501",
        slug="tiny",
        label_en="Tiny",
        applicability={"op": "eq", "var": "workflow_mode", "value": "RAW_TO_DCP"},
        min_sessions=10,  # 8 sessions cannot give 10 successful ones
    )
    assert c.evidence.status == "experimental"
    assert not c.promotable


# --- MP9: K5 loop ------------------------------------------------------------------------------


def test_plan_execution_divergence() -> None:
    d = compare_plan_to_execution("P1", [A, B, C], [A, C, B, D])
    assert d.omitted == () and d.unplanned == (D,) and d.reordered
    assert compare_plan_to_execution("P2", [A, B], [A, B]).is_empty
    assert compare_plan_to_execution("P3", [A, B, C], [A, C]).omitted == (B,)


def test_recurring_divergence_becomes_a_proposal_and_rare_does_not() -> None:
    divs = [compare_plan_to_execution(f"P{i}", [A, B, C], [A, C] if i < 3 else [A, B, C]) for i in range(8)]
    props = propose_revisions("MTH-1", divs)
    assert [(p.kind, p.tool, p.occurrences) for p in props] == [("make_optional", B, 3)]
    assert propose_revisions("MTH-1", divs[:3]) == []  # not enough runs to say anything


def _stats(runs: int, successes: int) -> MethodStats:
    t = K5ConfidenceTracker()
    for i in range(runs):
        t.ingest_agent_trace({"plan_id": f"P{i}", "method_id": "M", "completed": i < successes})
    return t.compute_stats("M")


def test_promotion_needs_verified_successes_not_just_completions() -> None:
    s = _stats(10, 10)
    assert promotion_decision(s, verified_successes=10, current_origin="curated") == "agent_validated"
    assert promotion_decision(s, verified_successes=2, current_origin="curated") is None
    assert promotion_decision(_stats(3, 3), verified_successes=3, current_origin="curated") is None
    assert promotion_decision(s, verified_successes=10, current_origin="agent_validated") is None
    assert promotion_decision(_stats(10, 6), verified_successes=6, current_origin="mined") is None


# --- MP10: the suite ---------------------------------------------------------------------------


def test_the_mined_method_is_equivalent_to_the_curated_one_on_the_suite() -> None:
    s = run_mining_suite()
    assert s.executable
    assert s.final_state_agreement == 1.0
    assert s.tools_missing == ()
    assert s.fork_recovered
    assert s.precedence_agreement >= 0.95
    assert s.guard_agreement >= 0.7
    assert s.promotable


def test_the_suite_is_deterministic() -> None:
    assert run_mining_suite() == run_mining_suite()


def test_randomness_in_the_generator_is_seeded() -> None:
    random.seed(0)
    first = generate(seed=5, sessions=6)
    random.seed(99)
    assert generate(seed=5, sessions=6) == first


def test_alternative_ways_of_reaching_the_goal_are_one_mandatory_step() -> None:
    """Regression: two finishing tools were two optional steps, so a method could end without either."""
    from metron_csk.mining import build_candidate

    events = [
        event
        for i, last in enumerate(["export_stage_09_profile", "generate_calibration_manifest"] * 3)
        for event in (
            ev(1, f"ALT-{i}", "load_stage_01_image", goal_id="GOL-000001"),
            ev(2, f"ALT-{i}", last, goal_outcome="success"),
        )
    ]
    caps = {
        "load_stage_01_image": "CAP-000001",
        "export_stage_09_profile": "CAP-000002",
        "generate_calibration_manifest": "CAP-000003",
    }
    candidate = build_candidate(
        episodes_of(events),
        cap_by_tool=caps,
        vocab=VOCAB,
        goal_id="GOL-000001",
        method_id="MTH-900502",
        slug="alternatives",
        label_en="Alternatives",
        applicability={"op": "eq", "var": "workflow_mode", "value": "RAW_TO_DCP"},
        validation_fraction=0.0,
    )
    steps = candidate.entity["body"]["steps"]
    assert [s["capability_any_of"] for s in steps] == [["CAP-000001"], ["CAP-000002", "CAP-000003"]]
    assert not any(s.get("optional") for s in steps)


# --- regressions: traces of 2026-12-30 ----------------------------------------------------------


def _fit_then_validate(*model_sets: list[str]) -> list[Episode]:
    """One session per set of models: the fit fills the list and the count, validation follows."""
    fit, validate = "fit_and_compare_stage_07_models", "run_stage_08_validation"
    eps: list[Episode] = []
    for i, models in enumerate(model_sets):
        empty: dict[str, Any] = {"fitted_models": [], "fitted_model_count": 0}
        fitted: dict[str, Any] = {"fitted_models": models, "fitted_model_count": len(models)}
        eps.extend(
            episodes_of(
                [
                    ev(1, f"L{i}", fit, state_before=empty, state_after=fitted),
                    ev(
                        2,
                        f"L{i}",
                        validate,
                        state_before=fitted,
                        state_after={**fitted, "validated_models": models},
                    ),
                ]
            )
        )
    return eps


def test_a_list_or_count_precondition_asks_for_something_not_for_the_observed_value() -> None:
    """Regression: the guard compared a list with ``eq``, which no predicate accepts."""
    same = ["linear_ccm", "lut_2d", "perceptual_ccm"]
    contracts = infer_tool_contracts(_fit_then_validate(same, same, same), VOCAB, min_sessions=3)
    guard = contracts["run_stage_08_validation"].guard
    assert guard == {
        "op": "and",
        "args": [
            {"op": "ge", "var": "fitted_model_count", "value": 1},
            {"op": "exists", "var": "fitted_models"},
        ],
    }
    assert validate_predicate_against_vocabulary(guard, VOCAB) == []


def test_a_fact_inherited_by_a_run_that_skips_its_producer_is_not_a_precondition() -> None:
    """Regression: the application kept ``uniformity_checked`` from the previous capture."""
    sample, check, prepare = (
        "run_stage_04_sampling",
        "run_stage_05_uniformity",
        "prepare_stage_05_06_dataset",
    )
    eps: list[Episode] = []
    for i, checks in enumerate((True, True, True, False)):
        state = {"measurements_sampled": False, "uniformity_checked": not checks}
        events: list[dict[str, Any]] = []
        plan = [(sample, {"measurements_sampled": True})]
        if checks:
            plan.append((check, {"uniformity_checked": True}))
        plan.append((prepare, {"prepared_dataset_available": True}))
        for seq, (tool, effect) in enumerate(plan, 1):
            after = {**state, **effect}
            events.append(ev(seq, f"U{i}", tool, state_before=state, state_after=after))
            state = after
        eps.extend(episodes_of(events))
    contracts = infer_tool_contracts(eps, VOCAB, min_sessions=3)
    assert contracts[prepare].preconditions == {"measurements_sampled": True}


def test_only_a_value_that_never_varied_is_proposed_as_default() -> None:
    """Regression: the most frequent chart layout was proposed for every chart, and nulls as values."""
    events: list[dict[str, Any]] = []
    for i, layout in enumerate(["classic"] * 6 + ["sg"] * 2):
        events.append(
            ev(
                1,
                f"D{i}",
                "detect_stage_02_target",
                goal_id="GOL-000001",
                goal_outcome="success",
                arguments={"layout_id": layout, "observer": None, "estimator": "median"},
            )
        )
    candidate = build_candidate(
        episodes_of(events),
        cap_by_tool={"detect_stage_02_target": "CAP-000006"},
        vocab=VOCAB,
        goal_id="GOL-000001",
        method_id="MTH-999999",
        slug="defaults",
        label_en="Defaults",
        applicability={"op": "eq", "var": "workflow_mode", "value": "RAW_TO_DCP"},
    )
    (step,) = candidate.entity["body"]["steps"]
    assert step["default_args"] == {"estimator": "median"}


def test_a_default_is_only_an_argument_the_tool_accepts() -> None:
    """Regression: parameters of the application's screen were proposed as arguments of the tool."""
    events = [
        ev(
            1,
            f"E{i}",
            "generate_calibration_manifest",
            goal_id="GOL-000001",
            goal_outcome="success",
            arguments={"mode": "full", "lut_size": 17},
        )
        for i in range(8)
    ]
    candidate = build_candidate(
        episodes_of(events),
        cap_by_tool={"generate_calibration_manifest": "CAP-000010"},
        vocab=VOCAB,
        goal_id="GOL-000001",
        method_id="MTH-999999",
        slug="accepted",
        label_en="Accepted",
        applicability={"op": "eq", "var": "workflow_mode", "value": "RAW_TO_DCP"},
        accepted_args={"generate_calibration_manifest": frozenset({"mode"})},
    )
    (step,) = candidate.entity["body"]["steps"]
    assert step["default_args"] == {"mode": "full"}


def test_the_legacy_table_agrees_with_the_operations_the_manifest_declares() -> None:
    """Regression: the screen's ``.cal`` save was mapped to the tool that cannot choose the model."""
    manifest = json.loads(
        (ROOT / "knowledge" / "contracts" / "camera_calibration.manifest.json").read_text(encoding="utf-8")
    )
    declared = {op: t["tool_name"] for t in manifest["tools"] for op in t.get("operation_ids", [])}
    assert declared["camera_calibration.cal_manifest.export"] == "export_stage_09_profile"
    assert {
        op: tool for op, tool in _APP_OPERATION_TO_TOOL.items() if op in declared and declared[op] != tool
    } == {}
