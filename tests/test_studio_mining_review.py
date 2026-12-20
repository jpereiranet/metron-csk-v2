"""MP3 (operation ids in the manifest) and MP8 (review gate for mined candidates)."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from benchmarks.mining_suite import CORPUS, mine_reference_candidate
from metron_csk.capabilities.manifest import (
    compute_capability_digest,
    ingest_manifest,
    validate_manifest,
)
from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.mining import (
    ingest_trace_events,
    operation_coverage,
    operation_map_from_capabilities,
    segment_episodes,
)
from metron_csk.studio import mining_review
from metron_csk.studio.__main__ import main

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads(
    (ROOT / "knowledge" / "contracts" / "camera_calibration.manifest.json").read_text("utf-8")
)
VOCAB, _ = load_vocabulary_yaml(ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml")
ENTITY_SCHEMA = json.loads((ROOT / "schemas" / "entity.schema.json").read_text("utf-8"))


def _with_operations(ops: dict[str, list[str]]) -> dict[str, Any]:
    """The application's manifest with only the given operations declared."""
    m = deepcopy(MANIFEST)
    for t in m["tools"]:
        t.pop("operation_ids", None)
        if t["tool_name"] in ops:
            t["operation_ids"] = ops[t["tool_name"]]
    return m


# --- MP3: the application declares which operation is which tool -------------------------------


def test_operation_ids_are_optional_and_do_not_change_the_contract_digest() -> None:
    declared = _with_operations({"load_stage_01_image": ["camera_calibration.raw.load"]})
    assert validate_manifest(declared, VOCAB) == []
    assert compute_capability_digest(declared["tools"]) == compute_capability_digest(MANIFEST["tools"])


def test_an_operation_cannot_belong_to_two_tools() -> None:
    clash = _with_operations(
        {
            "load_stage_01_image": ["camera_calibration.raw.load"],
            "detect_stage_02_target": ["camera_calibration.raw.load"],
        }
    )
    assert any("already belongs to" in e for e in validate_manifest(clash, VOCAB))


def test_a_malformed_operation_id_is_refused() -> None:
    assert validate_manifest(_with_operations({"load_stage_01_image": ["NotAnId"]}), VOCAB)


def test_the_capability_entity_carries_the_operation_ids_and_stays_schema_valid() -> None:
    entities = ingest_manifest(
        _with_operations({"load_stage_01_image": ["camera_calibration.raw.load"]}), VOCAB
    )
    cap = next(e for e in entities if e["body"]["tool_name"] == "load_stage_01_image")
    assert cap["body"]["operation_ids"] == ["camera_calibration.raw.load"]
    jsonschema.Draft202012Validator(ENTITY_SCHEMA).validate(cap)
    assert operation_map_from_capabilities(entities) == {"camera_calibration.raw.load": "load_stage_01_image"}


def _gui_events() -> list[Any]:
    path = ROOT / "tests" / "fixtures" / "traces" / "camera_calibration_gui_session.jsonl"
    return ingest_trace_events(path)


def test_the_manifest_map_wins_over_the_legacy_table() -> None:
    events = _gui_events()
    remapped = {"camera_calibration.raw.load": "run_stage_05_uniformity"}  # deliberately different
    legacy = segment_episodes(events)[0].tools
    declared = segment_episodes(events, operation_map=remapped)[0].tools
    assert legacy[0] == "load_stage_01_image"
    assert declared[0] == "run_stage_05_uniformity"


def test_coverage_tells_what_the_manifest_still_has_to_declare() -> None:
    events = _gui_events()
    none = operation_coverage(events, {})
    assert not none.complete and "camera_calibration.raw.load" in none.legacy_only
    full = operation_coverage(events, {o: "x" for o in {*none.legacy_only, *none.unresolved}})
    assert full.complete and not full.legacy_only and not full.unresolved


def test_the_application_manifest_declares_its_operation_ids() -> None:
    assert any("operation_ids" in t for t in MANIFEST["tools"])
    assert validate_manifest(MANIFEST, VOCAB) == []


# --- MP8: review gate --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def candidate() -> Any:
    return mine_reference_candidate()


def _caps() -> set[str]:
    return {e["entity_id"] for e in ingest_manifest(MANIFEST, VOCAB) if e["kind"] == "capability"}


def _accept(mid: str, tmp: Path, **kw: Any) -> Path:
    args: dict[str, Any] = {
        "reviewer": "J. Reviewer",
        "reviewed_on": "2026-12-17",
        "candidates_dir": tmp / "candidates",
        "accepted_dir": tmp / "accepted",
        "known_cap_ids": _caps(),
        "vocab": VOCAB,
    }
    args.update(kw)
    return mining_review.accept_candidate(mid, **args)


def test_a_saved_candidate_comes_with_a_report(candidate: Any, tmp_path: Path) -> None:
    mining_review.save_candidate(candidate, tmp_path / "candidates")
    (rep,) = mining_review.list_candidates(tmp_path / "candidates")
    assert rep["method_id"] == "MTH-900500" and rep["executable"] and rep["promotable"]
    assert rep["evidence"]["status"] in {"mined", "validated"}
    assert rep["branch_rules"] and "unexplained_choice_points" in rep


def test_accepting_needs_a_named_reviewer_and_records_it(candidate: Any, tmp_path: Path) -> None:
    mining_review.save_candidate(candidate, tmp_path / "candidates")
    with pytest.raises(mining_review.ReviewRefused, match="reviewer"):
        _accept("MTH-900500", tmp_path, reviewer="  ")
    target = _accept("MTH-900500", tmp_path)
    entity = json.loads(target.read_text("utf-8"))
    assert entity["review"]["reviewer"] == "J. Reviewer"
    assert entity["review"]["reviewed_at"] == "2026-12-17"
    assert entity["review"]["verification_level"] == "pending_visual_check"
    assert entity["status"] == "draft"
    with pytest.raises(mining_review.ReviewRefused, match="already accepted"):
        _accept("MTH-900500", tmp_path)


def test_an_unknown_candidate_is_refused(tmp_path: Path) -> None:
    with pytest.raises(mining_review.ReviewRefused, match="not a candidate"):
        _accept("MTH-999999", tmp_path)


def test_a_candidate_below_the_evidence_bar_is_refused(candidate: Any, tmp_path: Path) -> None:
    mining_review.save_candidate(candidate, tmp_path / "candidates")
    rp = tmp_path / "candidates" / "MTH-900500.report.json"
    report = json.loads(rp.read_text("utf-8"))
    report.update(promotable=False)
    report["evidence"].update(status="experimental", reasons=["2 successful session(s); 5 are needed"])
    rp.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(mining_review.ReviewRefused, match="experimental"):
        _accept("MTH-900500", tmp_path)
    assert not (tmp_path / "accepted").exists()


def test_the_gate_runs_again_at_acceptance(candidate: Any, tmp_path: Path) -> None:
    """A report that says 'promotable' does not replace the check: the file may have been edited since."""
    mining_review.save_candidate(candidate, tmp_path / "candidates")
    ep = tmp_path / "candidates" / "MTH-900500.json"
    entity = json.loads(ep.read_text("utf-8"))
    entity["body"]["steps"][0]["capability_any_of"] = ["CAP-999999"]
    ep.write_text(json.dumps(entity), encoding="utf-8")
    with pytest.raises(mining_review.ReviewRefused, match="CAP-999999"):
        _accept("MTH-900500", tmp_path)


def test_numbering_skips_every_id_already_used(tmp_path: Path) -> None:
    (tmp_path / "retired").mkdir()
    (tmp_path / "MTH-900003.json").write_text("{}")
    (tmp_path / "retired" / "MTH-900010.json").write_text("{}")
    (tmp_path / "MTH-900012.report.json").write_text("{}")
    assert mining_review.next_method_number([tmp_path, tmp_path / "retired", tmp_path / "nope"]) == 900012
    assert mining_review.next_method_number([]) == 900000


# --- the commands ------------------------------------------------------------------------------


def test_mine_corpus_then_review_then_accept_through_the_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out, accepted = tmp_path / "mining" / "candidates", tmp_path / "mining"
    assert main(["mine-corpus", str(CORPUS), "--out", str(out)]) == 0
    first = capsys.readouterr().out
    assert "MTH-900001" in first and "promotable" in first

    assert main(["review", "--candidates", str(out)]) == 0
    assert "MTH-900001" in capsys.readouterr().out

    assert (
        main(["review", "--candidates", str(out), "--accepted", str(accepted), "--accept", "MTH-900001"]) == 2
    )
    assert not (accepted / "MTH-900001.json").exists()  # no reviewer, nothing moved
    capsys.readouterr()

    rc = main(
        [
            "review",
            "--candidates",
            str(out),
            "--accepted",
            str(accepted),
            "--accept",
            "MTH-900001",
            "--reviewer",
            "QA",
        ]
    )
    assert rc == 0 and (accepted / "MTH-900001.json").exists()


def test_mine_corpus_never_writes_where_publish_reads(tmp_path: Path) -> None:
    out = tmp_path / "mining" / "candidates"
    assert main(["mine-corpus", str(CORPUS), "--out", str(out)]) == 0
    assert not list((tmp_path / "mining").glob("MTH-*.json"))
    assert list(out.glob("MTH-*.json"))


def test_a_candidate_with_too_little_evidence_is_reported_and_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "candidates"
    assert main(["mine-corpus", str(CORPUS), "--out", str(out), "--min-sessions", "500"]) == 0
    assert "NOT promotable" in capsys.readouterr().out
    rc = main(
        [
            "review",
            "--candidates",
            str(out),
            "--accepted",
            str(tmp_path / "acc"),
            "--accept",
            "MTH-900001",
            "--reviewer",
            "QA",
        ]
    )
    assert rc == 1 and "REFUSED" in capsys.readouterr().out
