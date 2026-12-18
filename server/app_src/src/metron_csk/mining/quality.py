"""M6: outcome labels, independent validation, evidence status and Pareto fronts (roadmap MP7, design 10.4).

Rules enforced here:

- *A candidate is not a method.* Without ``min_sessions`` successful sessions it is ``experimental``.
- *Fit is not validation.* A candidate is ``validated`` only when sessions held out from discovery succeed.
- Failed and abandoned episodes count against a candidate; they are never filtered out of the rate.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from metron_csk.mining.episodes import Episode
from metron_csk.mining.experience import _wilson_lower_bound


def split_sessions(
    episodes: Sequence[Episode], *, validation_fraction: float = 0.3
) -> tuple[list[Episode], list[Episode]]:
    """Deterministic train/validation split **by session** (all episodes of a session stay together).

    The assignment depends only on the session id, so it does not change when sessions are added.
    """
    train: list[Episode] = []
    validation: list[Episode] = []
    for ep in episodes:
        bucket = int(hashlib.sha256(ep.session_id.encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF
        (validation if bucket < validation_fraction else train).append(ep)
    return train, validation


@dataclass(frozen=True, slots=True)
class Rate:
    n: int
    successes: int

    @property
    def rate(self) -> float:
        return self.successes / self.n if self.n else 0.0

    @property
    def lower_bound(self) -> float:
        return _wilson_lower_bound(self.successes, self.n)


def success_rate(episodes: Sequence[Episode]) -> Rate:
    """Success among episodes with a declared outcome. ``unknown`` is not counted either way."""
    judged = [e for e in episodes if e.outcome in {"success", "failure", "abandoned"}]
    return Rate(n=len(judged), successes=sum(1 for e in judged if e.outcome == "success"))


@dataclass(frozen=True, slots=True)
class EvidenceReport:
    status: str  # insufficient | experimental | mined | validated
    discovery: Rate
    validation: Rate
    reasons: tuple[str, ...]

    @property
    def promotable(self) -> bool:
        return self.status in {"mined", "validated"}


def assess_evidence(
    discovery: Sequence[Episode],
    validation: Sequence[Episode],
    *,
    min_sessions: int = 5,
    min_validation: int = 2,
    min_validation_lower_bound: float = 0.5,
) -> EvidenceReport:
    d, v = success_rate(discovery), success_rate(validation)
    reasons: list[str] = []
    if d.successes == 0:
        return EvidenceReport("insufficient", d, v, ("no successful session",))
    if d.successes < min_sessions:
        reasons.append(f"{d.successes} successful session(s); {min_sessions} are needed")
        return EvidenceReport("experimental", d, v, tuple(reasons))
    if v.n < min_validation:
        reasons.append(
            f"{v.n} held-out session(s); fit alone is not validation ({min_validation} are needed)"
        )
        return EvidenceReport("mined", d, v, tuple(reasons))
    if v.lower_bound < min_validation_lower_bound:
        reasons.append(
            f"held-out success {v.successes}/{v.n} (lower bound {v.lower_bound}) "
            f"is below {min_validation_lower_bound}"
        )
        return EvidenceReport("mined", d, v, tuple(reasons))
    return EvidenceReport("validated", d, v, ())


def pareto_front(
    items: Sequence[Mapping[str, Any]], objectives: Mapping[str, str]
) -> list[Mapping[str, Any]]:
    """Non-dominated items. ``objectives`` maps a key to ``"min"`` or ``"max"``. Input order is kept.

    An item missing an objective is not comparable and is left out of the front.
    """
    for direction in objectives.values():
        if direction not in {"min", "max"}:
            raise ValueError(f"direction must be 'min' or 'max', not {direction!r}")

    def score(it: Mapping[str, Any]) -> tuple[float, ...] | None:
        if not all(k in it for k in objectives):
            return None
        return tuple(float(it[k]) * (1 if d == "min" else -1) for k, d in objectives.items())

    scored = [(it, score(it)) for it in items]
    comparable = [(it, s) for it, s in scored if s is not None]
    front: list[Mapping[str, Any]] = []
    for it, s in comparable:
        assert s is not None
        dominated = any(
            o is not None
            and all(a <= b for a, b in zip(o, s, strict=True))
            and any(a < b for a, b in zip(o, s, strict=True))
            for _, o in comparable
        )
        if not dominated:
            front.append(it)
    return front
