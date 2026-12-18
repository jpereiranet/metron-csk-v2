"""M5: parameters and decisions mined from episodes, and their contrast with curated decision points (MP6).

Three questions, all answered from the traces and nothing else:

1. Which values do callers *choose* for each parameter, as opposed to leaving the default?
   (``parameter_profile``)
2. When the process forks, which observed fact predicts the branch? (``learn_branch_rules``)
3. Do those forks, and the recorded deliberations, agree with the decision points already curated?
   (``contrast_with_decision_points``, ``deliberation_stats``)

A rule learned here is a *candidate*. It says what separated the branches in the sessions seen, not why.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

import yaml

from metron_csk.mining.episodes import Episode
from metron_csk.mining.process import END, ChoicePoint

# --- parameters --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ParamStats:
    name: str
    chosen: int  # executions where the caller passed the parameter
    defaulted: int  # executions where only the effective value carries it
    most_chosen: Any
    choices: Mapping[str, int]  # repr(value) -> count, most chosen first
    low: float | None
    high: float | None

    @property
    def chosen_ratio(self) -> float:
        total = self.chosen + self.defaulted
        return self.chosen / total if total else 0.0


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def parameter_profile(episodes: Sequence[Episode], tool: str) -> dict[str, ParamStats]:
    chosen: dict[str, list[Any]] = defaultdict(list)
    defaulted: Counter[str] = Counter()
    for ep in episodes:
        for st in ep.steps:
            if st.tool != tool:
                continue
            ev = st.event
            for k, v in ev.arguments.items():
                chosen[k].append(v)
            for k in ev.effective_arguments:
                if k not in ev.arguments:
                    defaulted[k] += 1
    out: dict[str, ParamStats] = {}
    for name in sorted(set(chosen) | set(defaulted)):
        values = chosen.get(name, [])
        counts = Counter(repr(v) for v in values)
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        mode_repr = ranked[0][0] if ranked else None
        mode = next((v for v in values if repr(v) == mode_repr), None)
        nums = [float(v) for v in values if _is_number(v)]
        out[name] = ParamStats(
            name=name,
            chosen=len(values),
            defaulted=defaulted[name],
            most_chosen=mode,
            choices=dict(ranked),
            low=min(nums) if nums else None,
            high=max(nums) if nums else None,
        )
    return out


# --- branch rules ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BranchRule:
    """``var <op> value`` predicts the branch: ``when_true`` if it holds, ``when_false`` otherwise."""

    after: str
    var: str
    op: str  # eq | le
    value: Any
    when_true: str
    when_false: str
    accuracy: float
    samples: int

    def predicate(self) -> dict[str, Any]:
        return {"op": self.op, "var": self.var, "value": self.value}


def _holds(op: str, actual: Any, value: Any) -> bool:
    if op == "le":
        return bool(_is_number(actual) and actual <= value)
    return bool(actual == value)


def _branch_samples(episodes: Sequence[Episode], cp: ChoicePoint) -> list[tuple[dict[str, Any], str]]:
    samples: list[tuple[dict[str, Any], str]] = []
    for ep in episodes:
        for i, st in enumerate(ep.steps):
            if st.tool != cp.after:
                continue
            nxt = ep.steps[i + 1] if i + 1 < len(ep.steps) else None
            label = nxt.tool if nxt else END
            if label not in cp.branches:
                continue
            facts: dict[str, Any] = dict(st.event.state_after)
            if nxt is not None:
                for rec in nxt.event.deliberations:
                    facts.update(rec.facts)
            if facts:
                samples.append((facts, label))
    return samples


def learn_branch_rules(
    episodes: Sequence[Episode],
    choice_points: Iterable[ChoicePoint],
    *,
    min_samples: int = 6,
    min_accuracy: float = 0.9,
) -> list[BranchRule]:
    """One-level decision tree per choice point. Deterministic; ties go to the smaller variable name."""
    rules: list[BranchRule] = []
    for cp in choice_points:
        samples = _branch_samples(episodes, cp)
        if len(samples) < min_samples:
            continue
        # Only variables present in every sample: a missing fact is not evidence for either side.
        names = sorted(set.intersection(*(set(f) for f, _ in samples)))
        candidates: list[tuple[tuple[float, str, str, str], BranchRule]] = []
        for var in names:
            values = [f[var] for f, _ in samples]
            tests: list[tuple[str, Any]] = []
            if all(_is_number(v) for v in values):
                # A threshold generalises; equality with a measured number does not.
                ordered = sorted(set(values))
                tests += [("le", (lo + hi) / 2) for lo, hi in pairwise(ordered)]
            else:
                distinct = {repr(v): v for v in values}
                tests += [("eq", distinct[r]) for r in sorted(distinct)]
            for op, value in tests:
                side: dict[bool, Counter[str]] = {True: Counter(), False: Counter()}
                for f, label in samples:
                    side[_holds(op, f[var], value)][label] += 1
                if not side[True] or not side[False]:
                    continue
                t_label = sorted(side[True].items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
                f_label = sorted(side[False].items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
                if t_label == f_label:
                    continue
                acc = (side[True][t_label] + side[False][f_label]) / len(samples)
                rule = BranchRule(cp.after, var, op, value, t_label, f_label, round(acc, 4), len(samples))
                candidates.append(((-acc, var, op, repr(value)), rule))
        if candidates:
            _, best = min(candidates, key=lambda c: c[0])
            if best.accuracy >= min_accuracy:
                rules.append(best)
    return rules


# --- contrast with curated decision points -----------------------------------------------------


@dataclass(frozen=True, slots=True)
class DecisionPointSpec:
    decision_id: str
    before: tuple[str, ...]
    when_vars: frozenset[str]


def _predicate_vars(node: Any) -> set[str]:
    found: set[str] = set()
    stack = [node]
    while stack:
        cur = stack.pop()
        if isinstance(cur, Mapping):
            if isinstance(cur.get("var"), str):
                found.add(cur["var"])
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return found


def load_decision_point_specs(directory: Path) -> list[DecisionPointSpec]:
    specs: list[DecisionPointSpec] = []
    for path in sorted(directory.glob("DIA-*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        delib = doc.get("deliberation")
        if not isinstance(delib, Mapping):
            continue
        specs.append(
            DecisionPointSpec(
                decision_id=str(doc["id"]),
                before=tuple(str(b) for b in delib.get("before", [])),
                when_vars=frozenset(_predicate_vars(delib.get("when"))),
            )
        )
    return specs


@dataclass(frozen=True, slots=True)
class DecisionContrast:
    rule: BranchRule
    status: str  # covered | other_condition | candidate_new
    decision_ids: tuple[str, ...]


def contrast_with_decision_points(
    rules: Iterable[BranchRule], specs: Iterable[DecisionPointSpec]
) -> list[DecisionContrast]:
    """Does a curated decision point already gate this fork on this fact?

    - ``covered``: a point gating one of the branch tools reads the variable that predicts the branch.
    - ``other_condition``: a point gates the branch but on other facts. Review its condition.
    - ``candidate_new``: nothing gates the branch: a candidate decision point.
    """
    specs = list(specs)
    out: list[DecisionContrast] = []
    for rule in rules:
        tools = {rule.when_true, rule.when_false} - {END}
        gating = [s for s in specs if tools & set(s.before)]
        ids = tuple(sorted(s.decision_id for s in gating))
        if any(rule.var in s.when_vars for s in gating):
            status = "covered"
        elif gating:
            status = "other_condition"
        else:
            status = "candidate_new"
        out.append(DecisionContrast(rule, status, ids))
    return out


# --- deliberation statistics -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DeliberationStats:
    decision_id: str
    occurrences: int
    resolved: int
    abandoned: int
    delegated: int
    followed_recommendation: int
    comparable: int  # resolved with a recommendation
    chosen: Mapping[str, int]

    @property
    def follow_rate(self) -> float | None:
        return self.followed_recommendation / self.comparable if self.comparable else None

    @property
    def abandon_rate(self) -> float:
        return self.abandoned / self.occurrences if self.occurrences else 0.0


def deliberation_stats(episodes: Sequence[Episode]) -> dict[str, DeliberationStats]:
    acc: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"n": 0, "res": 0, "ab": 0, "dele": 0, "fol": 0, "cmp": 0, "chosen": Counter()}
    )
    for ep in episodes:
        for st in ep.steps:
            for rec in st.event.deliberations:
                a = acc[rec.decision_id]
                a["n"] += 1
                if not rec.resolved:
                    a["ab"] += 1
                    continue
                a["res"] += 1
                a["chosen"][str(rec.chosen_option)] += 1
                if rec.decided_by == "delegation":
                    a["dele"] += 1
                if rec.followed_recommendation is not None:
                    a["cmp"] += 1
                    a["fol"] += int(rec.followed_recommendation)
    return {
        did: DeliberationStats(
            decision_id=did,
            occurrences=a["n"],
            resolved=a["res"],
            abandoned=a["ab"],
            delegated=a["dele"],
            followed_recommendation=a["fol"],
            comparable=a["cmp"],
            chosen=dict(sorted(a["chosen"].items())),
        )
        for did, a in sorted(acc.items())
    }


def overridden_decision_points(
    stats: Mapping[str, DeliberationStats], *, min_comparable: int = 5, max_follow_rate: float = 0.5
) -> list[str]:
    """Decision points whose recommendation is mostly not followed: their recommendation is suspect."""
    return sorted(
        did
        for did, s in stats.items()
        if s.comparable >= min_comparable and s.follow_rate is not None and s.follow_rate < max_follow_rate
    )
