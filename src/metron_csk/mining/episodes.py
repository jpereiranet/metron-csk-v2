"""M1-M3: normalisation, segmentation by goal and inference of tool contracts (roadmap MP3, MP4).

An *episode* is the part of one session that pursues one goal. Everything downstream (process discovery,
parameters, decisions, quality) works on episodes, never on raw events.

Pure and deterministic: no database, no network, no clock, no randomness.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from metron_csk.logic import StateVocabulary
from metron_csk.mining.pipeline import (
    TraceStepEvent,
    _is_completed_step,
    _resolve_tool,
)

OUTCOMES = ("success", "failure", "abandoned", "unknown")

# What a precondition asks of a list or of a count: that there is something. The models or the number of them
# that the recorded sessions happened to have are a choice of those sessions, not a requirement.
_NOT_EMPTY = "<not empty>"
_AT_LEAST_ONE = "<at least one>"


@dataclass(frozen=True, slots=True)
class Step:
    """A completed tool call inside an episode."""

    tool: str
    event: TraceStepEvent

    @property
    def sequence(self) -> int:
        return self.event.sequence


@dataclass(frozen=True, slots=True)
class Episode:
    session_id: str
    goal_id: str | None
    steps: tuple[Step, ...]
    failed_tools: tuple[str, ...] = ()
    outcome: str = "unknown"
    metrics: Mapping[str, float] = field(default_factory=dict)
    origin: str | None = None

    @property
    def tools(self) -> tuple[str, ...]:
        return tuple(s.tool for s in self.steps)

    @property
    def key(self) -> str:
        """Stable identity of the episode: session plus the sequence of its first step."""
        first = self.steps[0].sequence if self.steps else 0
        return f"{self.session_id}#{first}"


def _is_failed(ev: TraceStepEvent) -> bool:
    if ev.event_type == "operation.failed":
        return True
    return isinstance(ev.outcome, Mapping) and ev.outcome.get("execution_status") == "failed"


class _Accumulator:
    """The episode being built for one session."""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.goal: str | None = None
        self._reset()

    def _reset(self) -> None:
        self.steps: list[Step] = []
        self.failed: list[str] = []
        self.metrics: dict[str, float] = {}
        self.origin: str | None = None
        self.outcome: str | None = None

    def _saves_again(self, episodes: list[Episode]) -> bool:
        """True when all that followed a reached goal is reaching it again (a second export)."""
        if not episodes or not self.steps:
            return False
        last = episodes[-1]
        return (
            (last.session_id, last.goal_id, last.outcome) == (self.session_id, self.goal, "success")
            and self.outcome == "success"
            and all(s.event.goal_outcome == "success" for s in self.steps)
        )

    def flush_into(self, episodes: list[Episode]) -> None:
        if (self.steps or self.failed) and not self._saves_again(episodes):
            final = self.outcome or ("failure" if self.failed and not self.steps else "unknown")
            episodes.append(
                Episode(
                    session_id=self.session_id,
                    goal_id=self.goal,
                    steps=tuple(self.steps),
                    failed_tools=tuple(self.failed),
                    outcome=final,
                    metrics=dict(self.metrics),
                    origin=self.origin,
                )
            )
        self._reset()


def operation_map_from_capabilities(capabilities: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """``operation id -> tool name`` from the ``operation_ids`` the application declares in its manifest.

    This replaces the hand-written table in ``pipeline``: the application says which of its operations is
    which tool. An operation claimed by two tools is a manifest error and is refused at manifest validation.
    """
    out: dict[str, str] = {}
    for cap in capabilities:
        if cap.get("kind") != "capability":
            continue
        body = cap.get("body", {})
        for op in body.get("operation_ids", []):
            out[str(op)] = str(body["tool_name"])
    return out


def _tool_of(ev: TraceStepEvent, operation_map: Mapping[str, str] | None) -> str | None:
    if operation_map and ev.operation_id is not None and ev.operation_id in operation_map:
        return operation_map[ev.operation_id]
    return _resolve_tool(ev)


@dataclass(frozen=True, slots=True)
class OperationCoverage:
    """How the operations seen in traces were resolved to tools."""

    from_manifest: tuple[str, ...]
    legacy_only: tuple[str, ...]  # resolved by the hand-written table: the manifest should declare them
    unresolved: tuple[str, ...]  # resolved by neither

    @property
    def complete(self) -> bool:
        return not self.legacy_only and not self.unresolved


def operation_coverage(
    events: Iterable[TraceStepEvent], operation_map: Mapping[str, str]
) -> OperationCoverage:
    seen = sorted({e.operation_id for e in events if e.operation_id})
    manifest = [o for o in seen if o in operation_map]
    legacy = [o for o in seen if o not in operation_map and _resolve_tool_id(o) is not None]
    unresolved = [o for o in seen if o not in operation_map and _resolve_tool_id(o) is None]
    return OperationCoverage(tuple(manifest), tuple(legacy), tuple(unresolved))


def _resolve_tool_id(operation_id: str) -> str | None:
    probe = TraceStepEvent(0, "", "", None, operation_id, None, None, None, None, {}, {})
    return _resolve_tool(probe)


def segment_episodes(
    events: Iterable[TraceStepEvent],
    *,
    known_tools: Iterable[str] | None = None,
    operation_map: Mapping[str, str] | None = None,
) -> list[Episode]:
    """Split events into episodes: one per (session, goal), cut again after a declared goal outcome.

    ``operation_map`` (from the manifest) wins over the legacy table of ``pipeline``.
    Events that name no goal inherit the one in progress. Consecutive repetitions of the same tool are one
    step (a retry is not a second step). A tool that is not in ``known_tools`` is not a step.

    Reaching a goal again right after reaching it, with nothing else in between, is not a new episode: it
    would count as a whole run of the process made of its last step only.
    """
    known = set(known_tools) if known_tools is not None else None
    by_session: dict[str, list[TraceStepEvent]] = defaultdict(list)
    for ev in events:
        by_session[ev.session_id].append(ev)

    episodes: list[Episode] = []
    for session_id in sorted(by_session):
        acc = _Accumulator(session_id)
        for ev in sorted(by_session[session_id], key=lambda e: e.sequence):
            if ev.goal_id is not None and ev.goal_id != acc.goal:
                acc.flush_into(episodes)
                acc.goal = ev.goal_id
            tool = _tool_of(ev, operation_map)
            if tool is not None and (known is None or tool in known):
                if _is_failed(ev):
                    acc.failed.append(tool)
                elif _is_completed_step(ev) and not (acc.steps and acc.steps[-1].tool == tool):
                    acc.steps.append(Step(tool=tool, event=ev))
            acc.origin = acc.origin or ev.origin
            acc.metrics.update(ev.metrics)
            # An operation that has only started cannot have reached the goal; the outcome counts on
            # the event that completes it (and on events that are not operations).
            if ev.goal_outcome is not None and ev.event_type != "operation.started":
                acc.outcome = ev.goal_outcome if ev.goal_outcome in OUTCOMES else "unknown"
                acc.flush_into(episodes)
        acc.flush_into(episodes)
    return episodes


# --- M3: tool contracts inferred across sessions -----------------------------------------------


@dataclass(frozen=True, slots=True)
class ToolContract:
    tool: str
    executions: int  # executions that carried state
    sessions: int
    preconditions: Mapping[str, Any]
    effects: Mapping[str, Any]

    @property
    def guard(self) -> dict[str, Any] | None:
        """Preconditions as a predicate AST (``None`` when there is nothing to require)."""
        eqs = [_requirement(v, val) for v, val in sorted(self.preconditions.items())]
        if not eqs:
            return None
        return eqs[0] if len(eqs) == 1 else {"op": "and", "args": eqs}


def _requirement(var: str, value: Any) -> dict[str, Any]:
    if value == _NOT_EMPTY:
        return {"op": "exists", "var": var}
    if value == _AT_LEAST_ONE:
        return {"op": "ge", "var": var, "value": 1}
    return {"op": "eq", "var": var, "value": value}


def _asked_of(var: str, value: Any) -> Any:
    """The value a precondition compares: lists and counts are reduced to "there is something"."""
    if isinstance(value, list):
        return _NOT_EMPTY if value else value
    if var.endswith("_count") and isinstance(value, int) and value >= 1:
        return _AT_LEAST_ONE
    return value


def _inherited(
    episodes: Sequence[Episode], effects: Mapping[str, Mapping[str, Any]], tool: str, required: set[str]
) -> set[str]:
    """Required variables that some run of ``tool`` shows to be unnecessary.

    In that run the episode had already produced other requirements of the tool, so the process was under
    way, but not this one: the value the tool found was left over from earlier work (an application that
    does not clear it on a new input). An episode that produced none of them says nothing either way.
    """
    out: set[str] = set()
    for ep in episodes:
        produced: set[str] = set()
        for st in ep.steps:
            if st.tool == tool and produced & required:
                out |= required - produced
            produced |= set(effects.get(st.tool, {}))
    return out


def infer_tool_contracts(
    episodes: Sequence[Episode],
    vocab: StateVocabulary,
    *,
    min_sessions: int = 3,
    assumed: Mapping[str, Any] | None = None,
) -> dict[str, ToolContract]:
    """Preconditions and effects per tool, from before/after state shared across sessions.

    An effect is a variable that holds the *same* value after every execution and that the tool changed to it
    in more than half of its sessions: running a tool again finds the value already there, which does not
    deny the effect. A precondition is a
    process-produced variable (one that some tool sets) holding the *same* value before every execution. A
    tool seen in fewer than ``min_sessions`` sessions gets no contract: one session proves nothing shared.

    A list or a count is required to be non-empty, not to hold what the sessions happened to hold. A value
    that a run found without its episode having produced it, while it produced other requirements, is not a
    precondition (see ``_inherited``).

    Preconditions are reduced to a minimal set: one implied by what another precondition already requires, or
    already guaranteed by ``assumed`` (typically the applicability of the method), is dropped. What remains is
    *sufficient context seen in every session*; it is not proof of necessity, which sessions that never vary
    the
    order cannot show.
    """
    runs: dict[str, list[Step]] = defaultdict(list)
    for ep in episodes:
        for st in ep.steps:
            if st.event.state_before or st.event.state_after:
                runs[st.tool].append(st)

    def effect_of(st: Step) -> dict[str, Any]:
        b, a = st.event.state_before, st.event.state_after
        return {k: v for k, v in a.items() if k in vocab and (k not in b or b[k] != v)}

    effects: dict[str, dict[str, Any]] = {}
    for tool, sts in runs.items():
        sessions = {s.event.session_id for s in sts}
        if len(sessions) < min_sessions:
            continue
        changes = [(s.event.session_id, effect_of(s)) for s in sts]
        found: dict[str, Any] = {}
        for var in sorted({k for _, change in changes for k in change}):
            value = next(change[var] for _, change in changes if var in change)
            changed_in = {session for session, change in changes if var in change}
            held = all(s.event.state_after.get(var, object()) == value for s in sts)
            if held and len(changed_in) * 2 > len(sessions):
                found[var] = value
        effects[tool] = found

    # Only a value that some tool *sets* can be what enables another: ``x == False`` before the first tool of
    # the process is the starting state, not a requirement.
    produced = {(k, repr(_asked_of(k, v))) for e in effects.values() for k, v in e.items()}
    produced_vars = {k for k, _ in produced}
    contracts: dict[str, ToolContract] = {}
    for tool, eff in effects.items():
        sts = runs[tool]
        pre: dict[str, Any] | None = None
        for s in sts:
            asked = {k: _asked_of(k, v) for k, v in s.event.state_before.items()}
            seen = {
                k: v
                for k, v in asked.items()
                if k in produced_vars and k in vocab and (k, repr(v)) in produced
            }
            pre = seen if pre is None else {k: v for k, v in pre.items() if seen.get(k, object()) == v}
        # A variable the tool itself sets cannot be what enables it.
        pre = {k: v for k, v in (pre or {}).items() if k not in eff}
        leftover = _inherited(episodes, effects, tool, set(pre))
        pre = {k: v for k, v in pre.items() if k not in leftover}
        contracts[tool] = ToolContract(
            tool=tool,
            executions=len(sts),
            sessions=len({s.event.session_id for s in sts}),
            preconditions=pre,
            effects=eff,
        )
    return _reduce_preconditions(contracts, assumed or {})


def _reduce_preconditions(
    contracts: dict[str, ToolContract], assumed: Mapping[str, Any]
) -> dict[str, ToolContract]:
    Pair = tuple[str, str]
    producers: dict[Pair, list[str]] = defaultdict(list)
    for c in contracts.values():
        for k, v in c.effects.items():
            producers[(k, repr(_asked_of(k, v)))].append(c.tool)
    direct: dict[str, set[Pair]] = {
        t: {(k, repr(v)) for k, v in c.preconditions.items()} for t, c in contracts.items()
    }

    def needs(pair: Pair, seen: frozenset[Pair]) -> set[Pair]:
        """Everything that producing ``pair`` requires, transitively (only what every producer requires)."""
        if pair in seen or pair not in producers:
            return set()
        per_producer = []
        for tool in producers[pair]:
            reach = set(direct.get(tool, set()))
            for p in list(reach):
                reach |= needs(p, seen | {pair})
            per_producer.append(reach)
        return set.intersection(*per_producer) if per_producer else set()

    assumed_pairs = {(k, repr(v)) for k, v in assumed.items()}
    out: dict[str, ToolContract] = {}
    for tool, c in contracts.items():
        implied: set[Pair] = set()
        for p in direct[tool]:
            implied |= needs(p, frozenset())
        keep = {
            k: v
            for k, v in c.preconditions.items()
            if (k, repr(v)) not in implied and (k, repr(v)) not in assumed_pairs
        }
        out[tool] = ToolContract(c.tool, c.executions, c.sessions, keep, c.effects)
    return out
