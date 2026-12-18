"""Review gate for mined candidates (design 10.3 M10, roadmap MP8).

``studio publish`` takes every ``MTH-*.json`` in ``staging/mining/``. A candidate mined from a corpus must not
land there on its own, so it is written to ``staging/mining/candidates/`` together with a report, and moves to
``staging/mining/`` only when a named person accepts it. Acceptance is refused for a candidate that is not
executable or whose evidence is below the bar, and the gate is run again at that moment: a file that sat in
the folder is not trusted.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from metron_csk.logic import StateVocabulary
from metron_csk.mining import Candidate, check_agent_executable_gate

_ID = re.compile(r"^MTH-(\d{6})$")


class ReviewRefused(Exception):
    """A candidate cannot be accepted; the message says why."""


def next_method_number(directories: Iterable[Path], *, floor: int = 900000) -> int:
    """Highest ``MTH-nnnnnn`` seen in any of the directories (retired ones included), at least ``floor``."""
    best = floor
    for d in directories:
        for f in d.glob("MTH-*.json") if d.exists() else []:
            m = _ID.match(f.name.split(".")[0])
            if m:
                best = max(best, int(m.group(1)))
    return best


def candidate_report(c: Candidate) -> dict[str, Any]:
    conf = c.entity["body"]["confidence"]
    return {
        "method_id": c.entity["entity_id"],
        "promotable": c.promotable,
        "executable": c.verdict.passed,
        "gate_reasons": list(c.verdict.reasons),
        "evidence": {
            "status": c.evidence.status,
            "reasons": list(c.evidence.reasons),
            "discovery": {"episodes": c.evidence.discovery.n, "successes": c.evidence.discovery.successes},
            "validation": {"episodes": c.evidence.validation.n, "successes": c.evidence.validation.successes},
        },
        "branch_rules": [
            {
                "after": k.rule.after,
                "predicate": k.rule.predicate(),
                "accuracy": k.rule.accuracy,
                "samples": k.rule.samples,
                "against_curated_decision_points": k.status,
                "decision_points": list(k.decision_ids),
            }
            for k in c.contrasts
        ],
        "unexplained_choice_points": conf["unexplained_choice_points"],
        "steps_without_contract": conf["steps_without_contract"],
        "source_episodes": len(conf["source_episodes"]),
    }


def save_candidate(c: Candidate, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    method_id = str(c.entity["entity_id"])
    path = directory / f"{method_id}.json"
    path.write_text(json.dumps(c.entity, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (directory / f"{method_id}.report.json").write_text(
        json.dumps(candidate_report(c), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return path


def list_candidates(directory: Path) -> list[dict[str, Any]]:
    if not directory.exists():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("MTH-*.report.json"))]


def accept_candidate(
    method_id: str,
    *,
    reviewer: str,
    reviewed_on: str,
    candidates_dir: Path,
    accepted_dir: Path,
    known_cap_ids: set[str],
    vocab: StateVocabulary,
) -> Path:
    """Move a reviewed candidate to ``accepted_dir``. Refuses unless it still passes the gate."""
    if not reviewer.strip():
        raise ReviewRefused("a reviewer name is required")
    entity_path = candidates_dir / f"{method_id}.json"
    report_path = candidates_dir / f"{method_id}.report.json"
    if not entity_path.exists() or not report_path.exists():
        raise ReviewRefused(f"{method_id} is not a candidate in {candidates_dir}")
    entity: dict[str, Any] = json.loads(entity_path.read_text(encoding="utf-8"))
    report: Mapping[str, Any] = json.loads(report_path.read_text(encoding="utf-8"))

    if not report.get("promotable"):
        raise ReviewRefused(
            f"{method_id} is not promotable: evidence is {report['evidence']['status']!r} "
            f"({'; '.join(report['evidence']['reasons']) or 'see gate reasons'})"
        )
    verdict = check_agent_executable_gate(entity, known_cap_ids=known_cap_ids, vocab=vocab)
    if not verdict.passed:
        raise ReviewRefused(
            f"{method_id} no longer passes the executability gate: {'; '.join(verdict.reasons)}"
        )
    if (accepted_dir / f"{method_id}.json").exists():
        raise ReviewRefused(f"{method_id} was already accepted")

    entity["review"] = {
        **entity.get("review", {}),
        "reviewer": reviewer.strip(),
        "reviewed_at": reviewed_on,
        "verification_level": "pending_visual_check",
    }
    accepted_dir.mkdir(parents=True, exist_ok=True)
    target = accepted_dir / f"{method_id}.json"
    target.write_text(json.dumps(entity, indent=2) + "\n", encoding="utf-8")
    return target
