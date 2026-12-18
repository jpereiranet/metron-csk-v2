"""Deterministic SYNTHETIC trace corpus for the mining pipeline (roadmap MP2).

These are **not** recordings of real agent runs. They are generated from a declared process with known
properties, so the miner can be checked against a ground truth:

- 11-step single-capture RAW->DCP flow of ``GOL-000001``; ``run_stage_05_uniformity`` is optional
- the CGATS load does not depend on the chart: 40% of sessions do it right after the image
- the fork after ``run_stage_04_sampling`` follows ``exposure_homogeneity_max_rel_err > 0.05`` (with noise)
- ``tone curve`` is optional and unrelated to any fact
- ``DIA-900013`` gates ``prepare_stage_05_06_dataset``; the agent mostly follows the recommendation
- some sessions fail at the model fit, some are abandoned after sampling

Every event carries ``origin: "synthetic"``. Replace the corpus with real traces once ``trace_bridge`` emits
them (ADR 0012); the ground-truth constants below let tests detect a miner that stops recovering them.

Run ``python benchmarks/mining_corpus.py`` to regenerate ``tests/fixtures/traces/agent_corpus.jsonl``.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

GOAL_ID = "GOL-000001"
OUT_PATH = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "traces" / "agent_corpus.jsonl"

# Ground truth, asserted by the tests.
FORK_VAR = "exposure_homogeneity_max_rel_err"
FORK_THRESHOLD = 0.05
OPTIONAL_TOOLS = ("run_stage_05_uniformity", "configure_stage_08b_tone_curve")
DECISION_ID = "DIA-900013"

CHAIN = (
    ("load_stage_01_image", {"raw_loaded": True, "workflow_mode": "RAW_TO_DCP"}),
    ("detect_stage_02_target", {"target_detected": True}),
    ("confirm_stage_02_target", {"target_geometry_confirmed": True}),
    (
        "load_stage_03_cgats",
        {
            "reference_loaded": True,
            "illuminant_declared": True,
            "observer_declared": True,
            "xyz_scale_declared": True,
        },
    ),
    ("run_stage_04_sampling", {"measurements_sampled": True}),
    ("run_stage_05_uniformity", {"uniformity_checked": True}),
    ("prepare_stage_05_06_dataset", {"prepared_dataset_available": True}),
    ("fit_and_compare_stage_07_models", {"fitted_model_count": 1}),
    ("run_stage_08_validation", {}),
    ("configure_stage_08b_tone_curve", {"tone_curve_preset": "LINEAR_IDENTITY"}),
    ("export_stage_09_profile", {"profile_exported": True}),
)
INITIAL = {
    "raw_loaded": False,
    "target_detected": False,
    "target_geometry_confirmed": False,
    "reference_loaded": False,
    "illuminant_declared": False,
    "observer_declared": False,
    "xyz_scale_declared": False,
    "measurements_sampled": False,
    "uniformity_checked": False,
    "prepared_dataset_available": False,
    "fitted_model_count": 0,
    "profile_exported": False,
}


def _session(i: int, rng: random.Random, fate: str) -> list[dict[str, Any]]:
    sid = f"SYN-{i:03d}"
    homogeneity = round(rng.uniform(0.01, 0.045) if rng.random() < 0.5 else rng.uniform(0.06, 0.12), 4)
    noisy = rng.random() < 0.06  # the agent occasionally does the opposite of the usual
    runs_uniformity = (homogeneity > FORK_THRESHOLD) != noisy
    runs_tone = rng.random() < 0.5
    declare_dia = rng.random() < 0.55
    follows_recommendation = rng.random() < 0.8
    cgats_first = rng.random() < 0.4

    state = dict(INITIAL)
    events: list[dict[str, Any]] = []
    seq = 0

    def emit(tool: str, effects: dict[str, Any], **ext: Any) -> None:
        nonlocal seq, state
        seq += 1
        before = dict(state)
        state = {**state, **effects}
        csk = {
            "origin": "synthetic",
            "tool_name": tool,
            "goal_id": GOAL_ID,
            "plan_id": f"PLN-{sid}",
            **ext,
        }
        events.append(
            {
                "sequence": seq,
                "session_id": sid,
                "event_type": "operation.completed",
                "operation": f"camera_calibration.mcp.{tool}",
                "extensions": {"csk_m7": csk},
                "state_before": before,
                "state_after": dict(state),
            }
        )

    chain = list(CHAIN)
    if (
        cgats_first
    ):  # the reference data does not depend on the chart: agents often load it right after the image
        i = next(k for k, (t, _) in enumerate(chain) if t == "load_stage_03_cgats")
        chain.insert(1, chain.pop(i))
    for tool, effects in chain:
        if tool == "run_stage_05_uniformity" and not runs_uniformity:
            continue
        if tool == "configure_stage_08b_tone_curve" and not runs_tone:
            continue
        ext: dict[str, Any] = {}
        eff = dict(effects)
        if tool == "run_stage_04_sampling":
            eff[FORK_VAR] = homogeneity
            if fate == "abandoned":
                emit(tool, eff, goal_outcome="abandoned")
                return events
        if tool == "prepare_stage_05_06_dataset" and declare_dia:
            chosen = "declare" if follows_recommendation else "assume"
            resolved = rng.random() > 0.15
            ext["deliberations"] = [
                {
                    "decision_id": DECISION_ID,
                    "decider": "user",
                    "options_offered": ["declare", "assume"],
                    "recommended": "declare",
                    "chosen_option": chosen if resolved else None,
                    "decided_by": "answer" if resolved else None,
                    "facts": {
                        "finding.request.prepare_stage_05_06_dataset.capture_illuminant_declared": False
                    },
                }
            ]
            ext["arguments"] = {"capture_illuminant": "D50" if chosen == "declare" else "D65"}
            ext["effective_arguments"] = {"capture_illuminant": ext["arguments"]["capture_illuminant"]}
        if tool == "fit_and_compare_stage_07_models":
            degree = 3 if rng.random() < 0.4 else 2
            ext["arguments"] = {"degree": degree} if degree != 2 else {}
            ext["effective_arguments"] = {"degree": degree, "cv_splits": 5, "regularization": 0.001}
            if fate == "fit_failure":
                seq += 1
                events.append(
                    {
                        "sequence": seq,
                        "session_id": sid,
                        "event_type": "operation.failed",
                        "operation": f"camera_calibration.mcp.{tool}",
                        "outcome": {"execution_status": "failed"},
                        "extensions": {
                            "csk_m7": {
                                "origin": "synthetic",
                                "tool_name": tool,
                                "goal_id": GOAL_ID,
                                "plan_id": f"PLN-{sid}",
                                "goal_outcome": "failure",
                            }
                        },
                        "state_before": dict(state),
                        "state_after": dict(state),
                    }
                )
                return events
        if tool == "export_stage_09_profile":
            ext["arguments"] = {"format": "dcp"}
            ext["effective_arguments"] = {"format": "dcp", "icc_type": "MATRIX", "lut_size": 17}
            ext["goal_outcome"] = "success"
            ext["metrics"] = {"cv_delta_e00_mean": round(rng.uniform(1.8, 3.6), 3), "steps": float(seq + 1)}
        emit(tool, eff, **ext)
    return events


GENERATE_DEFAULTS: dict[str, int] = {"seed": 20261217, "sessions": 36}


def generate(seed: int = 20261217, sessions: int = 36) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    fates = ["success"] * (sessions - 6) + ["fit_failure"] * 4 + ["abandoned"] * 2
    rng.shuffle(fates)
    out: list[dict[str, Any]] = []
    for i, fate in enumerate(fates, start=1):
        out.extend(_session(i, rng, fate))
    return out


def main() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(e, sort_keys=True, ensure_ascii=False) for e in generate()]
    OUT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(lines)} events -> {OUT_PATH}")


if __name__ == "__main__":
    main()
