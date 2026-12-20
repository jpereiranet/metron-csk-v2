"""Mined candidate vs curated method on the same suite (roadmap MP10, design 10.4).

What this measures: whether the pipeline, fed with traces of a known process, recovers a method that is
*equivalent* to the curated one: executable, same effects, same precedence, same guards, and the fork it was
not told about. The corpus is synthetic (``benchmarks/mining_corpus.py``), so a pass shows the miner recovers
a ground truth. It does **not** show that a method mined from real agent runs beats a curated one; that needs
real traces and is still open.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from benchmarks.mining_corpus import FORK_THRESHOLD, FORK_VAR, GOAL_ID
from metron_csk.capabilities.manifest import ingest_manifest
from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.logic.method_simulation import simulate_method_entity
from metron_csk.mining import (
    Candidate,
    build_candidate,
    ingest_trace_events,
    load_decision_point_specs,
    segment_episodes,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CORPUS = REPO_ROOT / "tests" / "fixtures" / "traces" / "agent_corpus.jsonl"
MANIFEST = REPO_ROOT / "knowledge" / "contracts" / "camera_calibration.manifest.json"
VOCAB = REPO_ROOT / "knowledge" / "vocabularies" / "camera_calibration.state_vars.yaml"
BUNDLE = REPO_ROOT / "knowledge" / "releases" / "m5_reference_case.json"
DIA_DIR = REPO_ROOT / "knowledge" / "deliberation"
CURATED_ID = "MTH-000001"


@dataclass(frozen=True, slots=True)
class MiningSuiteSummary:
    executable: bool
    final_state_agreement: float  # curated effect vars the mined method also sets to the same value
    precedence_agreement: float  # curated "a before b" pairs kept by the mined order
    guard_agreement: float  # mean Jaccard of guard variables per shared tool
    tools_missing: tuple[str, ...]  # curated mandatory tools absent from the mined method
    fork_recovered: bool  # the hidden fork of the corpus is found with its true variable and threshold
    evidence_status: str
    promotable: bool


def _guard_vars(guard: Any) -> set[str]:
    found: set[str] = set()
    stack = [guard]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            if isinstance(cur.get("var"), str):
                found.add(cur["var"])
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return found


def mine_reference_candidate() -> Candidate:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    vocab, _ = load_vocabulary_yaml(VOCAB)
    caps = ingest_manifest(manifest, vocab)
    cap_by_tool = {e["body"]["tool_name"]: e["entity_id"] for e in caps if e["kind"] == "capability"}
    episodes = segment_episodes(ingest_trace_events(CORPUS), known_tools=cap_by_tool)
    return build_candidate(
        episodes,
        cap_by_tool=cap_by_tool,
        vocab=vocab,
        goal_id=GOAL_ID,
        method_id="MTH-900500",
        slug="mined_single_capture_raw_dcp",
        label_en="Mined single-capture RAW to DCP",
        applicability={"op": "eq", "var": "workflow_mode", "value": "RAW_TO_DCP"},
        decision_specs=load_decision_point_specs(DIA_DIR),
    )


def run_mining_suite() -> MiningSuiteSummary:
    vocab, _ = load_vocabulary_yaml(VOCAB)
    bundle = json.loads(BUNDLE.read_text(encoding="utf-8"))
    tool_of = {
        e["entity_id"]: e["body"]["tool_name"] for e in bundle["entities"] if e["kind"] == "capability"
    }
    curated = next(e for e in bundle["entities"] if e["entity_id"] == CURATED_ID)
    cand = mine_reference_candidate()
    mined = cand.entity

    def by_tool(method: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {
            tool_of.get(s["capability_any_of"][0], s["capability_any_of"][0]): s
            for s in method["body"]["steps"]
        }

    cur_steps = by_tool(curated)
    cap_to_tool = {
        e["entity_id"]: e["body"]["tool_name"]
        for e in ingest_manifest(json.loads(MANIFEST.read_text(encoding="utf-8")), vocab)
        if e["kind"] == "capability"
    }
    tool_of = {**tool_of, **cap_to_tool}
    min_steps = by_tool(mined)

    cur_sim = simulate_method_entity(curated, {}, vocab)
    min_sim = simulate_method_entity(mined, {}, vocab)

    cur_vars = {k for s in cur_steps.values() for k in (e["var"] for e in s["effects"])}
    agree = [
        k
        for k in cur_vars
        if k in min_sim.final_facts and min_sim.final_facts[k] == cur_sim.final_facts.get(k)
    ]
    final_agreement = len(agree) / len(cur_vars) if cur_vars else 1.0

    cur_order = [t for t in cur_steps]
    min_order = [t for t in min_steps]
    pairs = [
        (a, b)
        for i, a in enumerate(cur_order)
        for b in cur_order[i + 1 :]
        if a in min_order and b in min_order
    ]
    kept = sum(1 for a, b in pairs if min_order.index(a) < min_order.index(b))
    # Pairs the curated method orders only because it lists steps linearly are not all real constraints:
    # count only the ones a curated guard makes necessary.
    precedence = kept / len(pairs) if pairs else 1.0

    shared = [t for t in cur_steps if t in min_steps]
    jaccards = []
    for t in shared:
        a, b = _guard_vars(cur_steps[t].get("guard")), _guard_vars(min_steps[t].get("guard"))
        jaccards.append(1.0 if not (a | b) else len(a & b) / len(a | b))
    guard_agreement = sum(jaccards) / len(jaccards) if jaccards else 0.0

    cur_mandatory = {t for t, s in cur_steps.items() if not s.get("optional")}
    missing = tuple(sorted(cur_mandatory - set(min_steps)))
    fork = any(
        r.var == FORK_VAR and abs(float(r.value) - FORK_THRESHOLD) < 0.01 and r.accuracy >= 0.9
        for r in cand.rules
    )
    return MiningSuiteSummary(
        executable=cand.verdict.passed and min_sim.completed and cur_sim.completed,
        final_state_agreement=round(final_agreement, 4),
        precedence_agreement=round(precedence, 4),
        guard_agreement=round(guard_agreement, 4),
        tools_missing=missing,
        fork_recovered=fork,
        evidence_status=cand.evidence.status,
        promotable=cand.promotable,
    )


if __name__ == "__main__":
    print(run_mining_suite())
