"""M4: process discovery over episodes (ADR 0013). Directly-follows graph, variants, optionals, choices.

Deterministic: every collection that leaves this module is sorted explicitly.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise

from metron_csk.mining.episodes import Episode

END = "<end>"


@dataclass(frozen=True, slots=True)
class ChoicePoint:
    """After ``after`` the process continues in more than one way, each way seen often enough."""

    after: str
    branches: Mapping[str, int]  # next tool (or END) -> number of episodes taking it

    @property
    def total(self) -> int:
        return sum(self.branches.values())


@dataclass(frozen=True, slots=True)
class ProcessModel:
    goal_id: str | None
    episodes: int
    variants: tuple[tuple[tuple[str, ...], int], ...]  # most frequent first
    dfg: Mapping[tuple[str, str], int]
    activity_support: Mapping[str, int]  # tool -> episodes containing it
    backbone: tuple[str, ...]  # ordered activities kept after the frequency filter
    mandatory: tuple[str, ...]
    optional: tuple[str, ...]
    choice_points: tuple[ChoicePoint, ...]  # exclusive: some episode does not run every branch
    ordering_forks: tuple[ChoicePoint, ...] = ()  # every branch runs in every episode; only the order varies

    def support_ratio(self, tool: str) -> float:
        return self.activity_support.get(tool, 0) / self.episodes if self.episodes else 0.0


def discover_process(
    episodes: Sequence[Episode],
    *,
    min_activity_ratio: float = 0.2,
    min_branch_count: int = 2,
    min_branch_ratio: float = 0.1,
) -> ProcessModel:
    """Discover the process of a set of episodes of one goal.

    ``min_activity_ratio`` drops activities seen in too few episodes (noise). A choice point needs at least
    two successors that each reach both ``min_branch_count`` episodes and ``min_branch_ratio`` of the flow.
    """
    traces = [e.tools for e in episodes if e.steps]
    n = len(traces)
    goal = next((e.goal_id for e in episodes if e.goal_id), None)
    if n == 0:
        return ProcessModel(goal, 0, (), {}, {}, (), (), (), (), ())

    variant_counts = Counter(traces)
    variants = tuple(sorted(variant_counts.items(), key=lambda kv: (-kv[1], kv[0])))
    support: Counter[str] = Counter()
    first_pos: dict[str, list[float]] = defaultdict(list)
    for t in traces:
        for tool in set(t):
            support[tool] += 1
        for i, tool in enumerate(t):
            if tool not in t[:i]:
                first_pos[tool].append(i / max(1, len(t) - 1))

    kept = {tool for tool, c in support.items() if c / n >= min_activity_ratio}
    dfg: Counter[tuple[str, str]] = Counter()
    for t in traces:
        path = [x for x in t if x in kept]
        for a, b in pairwise(path):
            dfg[(a, b)] += 1
        if path:
            dfg[(path[-1], END)] += 1

    backbone = tuple(sorted(kept, key=lambda tool: (sum(first_pos[tool]) / len(first_pos[tool]), tool)))
    mandatory = tuple(t for t in backbone if support[t] == n)
    optional = tuple(t for t in backbone if support[t] < n)

    out_flow: dict[str, Counter[str]] = defaultdict(Counter)
    for (a, b), c in dfg.items():
        out_flow[a][b] += c
    choices: list[ChoicePoint] = []
    orderings: list[ChoicePoint] = []
    for a in sorted(out_flow):
        total = sum(out_flow[a].values())
        real = {
            b: c for b, c in out_flow[a].items() if c >= min_branch_count and c / total >= min_branch_ratio
        }
        if len(real) >= 2:
            cp = ChoicePoint(after=a, branches=dict(sorted(real.items())))
            # Ordering, not choice: in every episode through ``a`` every branch tool runs somewhere.
            through = [t for t in traces if a in t]
            if END not in real and all(set(real) <= set(t) for t in through):
                orderings.append(cp)
            else:
                choices.append(cp)

    return ProcessModel(
        goal_id=goal,
        episodes=n,
        variants=variants,
        dfg=dict(sorted(dfg.items())),
        activity_support=dict(sorted(support.items())),
        backbone=backbone,
        mandatory=mandatory,
        optional=optional,
        choice_points=tuple(choices),
        ordering_forks=tuple(orderings),
    )
