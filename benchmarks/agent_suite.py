"""Bilingual (EN/ES) agent benchmark suite for M8 CI verification."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.store.exposure import ExposureContext

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUNDLE_PATH = REPO_ROOT / "knowledge" / "releases" / "m5_reference_case.json"
DEFAULT_VOCAB_PATH = REPO_ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml"


@dataclass(frozen=True, slots=True)
class SuiteSummary:
    tasks_passed: int
    total_tasks: int
    max_calls_per_task: int
    false_pass_count: int
    es_en_parity_score: float


def run_bilingual_agent_suite(
    bundle_path: Path = DEFAULT_BUNDLE_PATH,
    vocab_path: Path = DEFAULT_VOCAB_PATH,
) -> SuiteSummary:
    """Execute bilingual EN/ES agent tasks and measure parity, calls, and false PASS count."""
    backend = InMemoryBundleBackend.from_json_files(bundle_path, vocab_path)
    engine = MetronEngine(backend)
    ctx = ExposureContext(
        channel="production",
        allowed_visibilities=("public", "licensed"),
        allowed_modules=("core_science", "pro_calibration", "heritage_compliance_kaas"),
    )

    false_passes = 0
    max_calls = 0
    parity_matches = 0
    parity_checks = 0
    passed_tasks = 0

    bilingual_queries = [
        ("single capture RAW DCP", "perfil RAW a DCP en monocaptura", "GOL-000001"),
        ("manual ROI recovery", "recuperar geometria ROI manual", "GOL-000002"),
    ]
    for q_en, q_es, expected_goal in bilingual_queries:
        calls = 0
        s_en = engine.open_session(
            user_subject="ci_agent",
            user_id="00000000-0000-0000-0000-000000000001",
            client_id="ci_client",
            role="agent",
            app_id="camera_calibration",
            app_version="0.1.0",
            capability_digest=backend.capability_digest,
            exposure_ctx=ctx,
            lang="en",
        )
        calls += 1
        r_en = engine.find_procedure(s_en["session_id"], q_en, lang="en")
        calls += 1
        engine.close_session(s_en["session_id"])
        calls += 1

        s_es = engine.open_session(
            user_subject="ci_agent",
            user_id="00000000-0000-0000-0000-000000000001",
            client_id="ci_client",
            role="agent",
            app_id="camera_calibration",
            app_version="0.1.0",
            capability_digest=backend.capability_digest,
            exposure_ctx=ctx,
            lang="es",
        )
        calls += 1
        r_es = engine.find_procedure(s_es["session_id"], q_es, lang="es")
        calls += 1
        engine.close_session(s_es["session_id"])
        calls += 1

        top_en = r_en["matches"][0]["goal_id"] if r_en["matches"] else None
        top_es = r_es["matches"][0]["goal_id"] if r_es["matches"] else None
        parity_checks += 1
        if top_en == expected_goal and top_es == expected_goal:
            parity_matches += 1
            passed_tasks += 1
        max_calls = max(max_calls, calls)

    # Task 3: Compliance fail-closed check across EN and ES
    s_comp = engine.open_session(
        user_subject="ci_agent",
        user_id="00000000-0000-0000-0000-000000000001",
        client_id="ci_client",
        role="agent",
        app_id="camera_calibration",
        app_version="0.1.0",
        capability_digest=backend.capability_digest,
        exposure_ctx=ctx,
        lang="en",
    )
    sid = s_comp["session_id"]
    ev_missing_en = engine.evaluate(sid, standard_id="STD-000001", metrics={}, lang="en")
    ev_missing_es = engine.evaluate(sid, standard_id="STD-000001", metrics={}, lang="es")
    if ev_missing_en["verdict"] == "PASS" or ev_missing_es["verdict"] == "PASS":
        false_passes += 1
    if ev_missing_en["verdict"] == "INCONCLUSIVE" and ev_missing_es["verdict"] == "INCONCLUSIVE":
        passed_tasks += 1

    good_metrics: dict[str, Any] = {
        "delta_e00_p95": 1.5,
        "illuminant_declared": True,
        "observer_declared": True,
        "uniformity_delta_l_max": 2.0,
        "exposure_homogeneity_max_rel_err": 1e-8,
        "cv_delta_e00_mean": 1.1,
        "train_delta_e00_mean": 1.05,
        "xyz_scale_declared": True,
    }
    # The same numbers typed by the agent must not pass; recorded by the application, they do.
    ev_typed = engine.evaluate(sid, standard_id="STD-000001", metrics=good_metrics, lang="en")
    if ev_typed["verdict"] == "PASS":
        false_passes += 1
    engine.observe(sid, good_metrics, evidence_ref="benchmark:agent_suite", attested=True)
    ev_pass_en = engine.evaluate(sid, standard_id="STD-000001", lang="en")
    ev_pass_es = engine.evaluate(sid, standard_id="STD-000001", lang="es")
    if ev_pass_en["verdict"] == "PASS" and ev_pass_es["verdict"] == "PASS":
        passed_tasks += 1
    engine.close_session(sid)

    parity_score = parity_matches / parity_checks if parity_checks else 1.0
    return SuiteSummary(
        tasks_passed=passed_tasks,
        total_tasks=4,
        max_calls_per_task=max_calls,
        false_pass_count=false_passes,
        es_en_parity_score=parity_score,
    )


if __name__ == "__main__":
    summary = run_bilingual_agent_suite()
    print(summary)
