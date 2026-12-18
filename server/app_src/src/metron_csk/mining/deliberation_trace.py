"""Deliberation records carried by trace events (ADR 0012, roadmap MP1).

A trace event that was gated by decision points carries, under ``extensions.csk_m7.deliberations``, one
record per decision point: what was offered, what Metron recommended, what was chosen, who decided and
the facts that held at that moment. Without the offered options the miner sees only the path taken and
cannot tell a decision from a coincidence.

Pure and deterministic: no database, no network, no clock.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

SCHEMA_VERSION = 1
DECIDED_BY = ("answer", "delegation")
DECIDERS = ("agent", "user")


@dataclass(frozen=True, slots=True)
class DeliberationRecord:
    decision_id: str
    decider: str
    options_offered: tuple[str, ...]
    recommended: str | None
    chosen_option: str | None  # None: the decision was shown and never resolved (abandoned)
    decided_by: str | None  # ``answer`` | ``delegation``; None when unresolved
    facts: Mapping[str, Any] = field(default_factory=dict)
    release_id: str | None = None

    @property
    def resolved(self) -> bool:
        return self.chosen_option is not None

    @property
    def followed_recommendation(self) -> bool | None:
        """``None`` when there is nothing to compare: no recommendation or no resolution."""
        if self.recommended is None or self.chosen_option is None:
            return None
        return self.chosen_option == self.recommended

    @property
    def alternatives_not_taken(self) -> tuple[str, ...]:
        return tuple(o for o in self.options_offered if o != self.chosen_option)


def _record_issues(raw: Mapping[str, Any]) -> list[str]:
    issues: list[str] = []
    if not isinstance(raw.get("decision_id"), str) or not raw["decision_id"]:
        issues.append("'decision_id' must be a non-empty string")
    if raw.get("decider") not in DECIDERS:
        issues.append(f"'decider' must be one of {list(DECIDERS)}")
    offered = raw.get("options_offered")
    if not isinstance(offered, list) or not offered or not all(isinstance(o, str) and o for o in offered):
        issues.append("'options_offered' must list at least one option id")
        offered = []
    elif len(set(offered)) != len(offered):
        issues.append("'options_offered' has duplicate ids")
    recommended = raw.get("recommended")
    if recommended is not None and recommended not in offered:
        issues.append(f"'recommended' {recommended!r} is not among the options offered")
    chosen = raw.get("chosen_option")
    decided_by = raw.get("decided_by")
    if chosen is None:
        if decided_by is not None:
            issues.append("'decided_by' is set but no option was chosen")
    else:
        if chosen not in offered:
            issues.append(f"'chosen_option' {chosen!r} is not among the options offered")
        if decided_by not in DECIDED_BY:
            issues.append(f"'decided_by' must be one of {list(DECIDED_BY)} when an option was chosen")
    facts = raw.get("facts", {})
    if not isinstance(facts, Mapping):
        issues.append("'facts' must be an object")
    return issues


def parse_deliberations(raw: Any) -> tuple[list[DeliberationRecord], list[str]]:
    """Parse ``csk_m7.deliberations``. Malformed records are reported, never silently dropped or guessed."""
    if raw is None:
        return [], []
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return [], ["'deliberations' must be a list"]
    records: list[DeliberationRecord] = []
    problems: list[str] = []
    for i, item in enumerate(raw):
        if not isinstance(item, Mapping):
            problems.append(f"deliberations[{i}]: must be an object")
            continue
        issues = _record_issues(item)
        if issues:
            label = item.get("decision_id") if isinstance(item.get("decision_id"), str) else i
            problems.extend(f"deliberations[{label}]: {m}" for m in issues)
            continue
        records.append(
            DeliberationRecord(
                decision_id=str(item["decision_id"]),
                decider=str(item["decider"]),
                options_offered=tuple(str(o) for o in item["options_offered"]),
                recommended=item.get("recommended"),
                chosen_option=item.get("chosen_option"),
                decided_by=item.get("decided_by"),
                facts=dict(item.get("facts") or {}),
                release_id=item.get("release_id"),
            )
        )
    return records, problems


# --- decisions the application itself records (``decision.recorded``) --------------------------


@dataclass(frozen=True, slots=True)
class AppDecisionRecord:
    """A decision the *application* logged: what it chose among, not a Metron decision point.

    ``alternatives`` are artifact ids (candidate models, profiles...), so they say how many options existed
    and which one was taken, not what each was. ``matches_recommendation`` is ``None`` when nothing was
    recommended.
    """

    decision_id: str
    decision_type: str
    decision_maker_type: str  # human | deterministic_advisor | agent ...
    alternatives: tuple[str, ...]
    selected: str | None
    recommended: str | None
    rejected: tuple[str, ...]
    matches_recommendation: bool | None
    reason_status: str | None

    @property
    def alternatives_not_taken(self) -> tuple[str, ...]:
        return tuple(a for a in self.alternatives if a != self.selected)


def parse_app_decisions(raw: Any) -> tuple[list[AppDecisionRecord], list[str]]:
    """Parse the ``decision`` objects of ``decision.recorded`` events. Malformed ones are reported."""
    if raw is None:
        return [], []
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return [], ["'app_decisions' must be a list"]
    out: list[AppDecisionRecord] = []
    problems: list[str] = []
    for i, d in enumerate(raw):
        if not isinstance(d, Mapping) or not isinstance(d.get("decision_id"), str):
            problems.append(f"app_decisions[{i}]: needs a 'decision_id'")
            continue
        alts = d.get("alternatives") or []
        if not isinstance(alts, list):
            problems.append(f"app_decisions[{d['decision_id']}]: 'alternatives' must be a list")
            continue
        out.append(
            AppDecisionRecord(
                decision_id=d["decision_id"],
                decision_type=str(d.get("decision_type") or "unknown"),
                decision_maker_type=str(d.get("decision_maker_type") or "unknown"),
                alternatives=tuple(str(a) for a in alts),
                selected=d.get("selected_artifact"),
                recommended=d.get("recommended_artifact"),
                rejected=tuple(str(a) for a in d.get("rejected_artifacts") or []),
                matches_recommendation=d.get("selection_matches_recommendation"),
                reason_status=d.get("reason_status"),
            )
        )
    return out, problems
