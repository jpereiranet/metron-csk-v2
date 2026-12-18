"""Read a session directory written by the application's trace recorder (roadmap MP2, MP3).

The recorder does not write what the miner reads. This adapter closes the gap without changing either side:

- operations carry ``state_before_ref`` / ``state_after_ref`` that point into ``projections/states.json``, and
  each snapshot holds the facts of **one module**. The miner needs the state of the whole session, so the
  adapter keeps a running state and applies each snapshot to it, in event order;
- parameters are ``requested_parameters`` / ``effective_parameters`` / ``resolved_defaults``;
- ``decision.recorded`` events have no operation: each is attached to the operation that follows it.

Fact names are the application's. Only a name that is in the Metron state vocabulary (or an alias a person has
*confirmed*, see ``load_confirmed_aliases``) reaches the contracts; ``fact_alignment`` says what did not.

Pure apart from reading files: no clock, no network.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from metron_csk.logic import StateVocabulary

EVENTS = Path("canonical") / "events.jsonl"
STATES = Path("projections") / "states.json"


def _flatten(facts: Mapping[str, Any]) -> dict[str, Any]:
    """Leaves of a snapshot by their own name; module nesting (``modules.<m>.<fact>``) is dropped."""
    out: dict[str, Any] = {}

    def walk(node: Mapping[str, Any]) -> None:
        for key, value in node.items():
            if key == "modules" and isinstance(value, Mapping):
                for sub in value.values():
                    if isinstance(sub, Mapping):
                        walk(sub)
            elif isinstance(value, Mapping):
                walk(value)
            else:
                out[str(key)] = value

    walk(facts)
    return out


def load_confirmed_aliases(path: Path) -> dict[str, str]:
    """``fact name -> Metron variable`` for the aliases a person confirmed. Proposed ones are not applied."""
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {
        str(a["fact"]): str(a["var"])
        for a in doc.get("aliases", [])
        if isinstance(a, Mapping) and a.get("status") == "confirmed"
    }


def _read_events(directory: Path) -> list[dict[str, Any]]:
    path = directory / EVENTS
    lines = path.read_text(encoding="utf-8").splitlines()
    return sorted((json.loads(line) for line in lines if line.strip()), key=lambda e: int(e["sequence"]))


def _read_states(directory: Path) -> dict[str, Mapping[str, Any]]:
    path = directory / STATES
    if not path.exists():
        return {}
    return {str(s["state_id"]): s for s in json.loads(path.read_text(encoding="utf-8"))}


def load_session_directory(
    directory: Path, *, aliases: Mapping[str, str] | None = None
) -> list[dict[str, Any]]:
    """The events of a session as the plain dicts ``ingest_trace_events`` reads.

    Operation events get the running session state before and after them. ``aliases`` adds, for each fact
    named in it, the same value under the Metron variable it maps to (the fact keeps its own name too).
    """
    events = _read_events(directory)
    states = _read_states(directory)
    alias = dict(aliases or {})

    world: dict[str, Any] = {}

    def apply(snapshot: Mapping[str, Any] | None) -> None:
        if snapshot is None:
            return
        flat = _flatten(snapshot.get("facts", {}))
        world.update(flat)
        for fact, var in alias.items():
            if fact in flat:
                world[var] = flat[fact]

    opening = sorted(
        (s for s in states.values() if s.get("module_id") == "global"), key=lambda s: str(s["captured_at"])
    )
    apply(opening[0] if opening else None)

    pending: list[dict[str, Any]] = []  # decisions waiting for the operation that follows them
    out: list[dict[str, Any]] = []
    last_operation: dict[str, Any] | None = None
    for ev in events:
        item = dict(ev)
        ext = {**(item.get("extensions") or {})}
        csk = dict(ext.get("csk_m7") or {})
        csk.setdefault("origin", item.get("capture_origin"))
        csk.setdefault("actor_type", (item.get("actor") or {}).get("actor_type"))

        if item["event_type"] == "decision.recorded":
            decision = (item.get("payload") or {}).get("decision")
            if isinstance(decision, Mapping):
                pending.append(dict(decision))

        item["arguments"] = dict(item.get("requested_parameters") or {})
        item["effective_arguments"] = dict(item.get("effective_parameters") or {})

        if item["event_type"].startswith("operation."):
            apply(states.get(str(item.get("state_before_ref"))))
            item["state_before"] = dict(world)
            if item["event_type"] == "operation.completed":
                apply(states.get(str(item.get("state_after_ref"))))
                item["state_after"] = dict(world)
                if pending:
                    csk["app_decisions"] = [*csk.get("app_decisions", []), *pending]
                    pending = []
                last_operation = item
        ext["csk_m7"] = csk
        item["extensions"] = ext
        out.append(item)

    if pending and last_operation is not None:  # decisions after the last operation belong to it
        csk = last_operation["extensions"]["csk_m7"]
        csk["app_decisions"] = [*csk.get("app_decisions", []), *pending]
    return out


@dataclass(frozen=True, slots=True)
class FactAlignment:
    aligned: tuple[str, ...]  # observed facts that are Metron variables, by name
    aliased: Mapping[str, str]  # observed facts reaching a Metron variable through a confirmed alias
    unaligned: tuple[str, ...]  # observed facts with no Metron variable
    never_observed: tuple[str, ...]  # expected Metron variables no fact provides

    @property
    def coverage(self) -> float:
        seen = len(self.aligned) + len(self.aliased)
        total = seen + len(self.unaligned)
        return seen / total if total else 1.0


def observed_fact_names(directory: Path) -> set[str]:
    names: set[str] = set()
    for snapshot in _read_states(directory).values():
        names |= set(_flatten(snapshot.get("facts", {})))
    return names


def fact_alignment(
    directory: Path,
    vocab: StateVocabulary,
    *,
    aliases: Mapping[str, str] | None = None,
    expected: Iterable[str] = (),
) -> FactAlignment:
    """How much of what the application recorded is usable by name, and what is missing.

    ``expected`` are the Metron variables something relies on (typically those in the guards and effects of
    the curated methods): the ones no observed fact provides come back in ``never_observed``.
    """
    alias = dict(aliases or {})
    observed = observed_fact_names(directory)
    aligned = sorted(n for n in observed if n in vocab)
    aliased = {n: alias[n] for n in sorted(observed) if n in alias and alias[n] in vocab}
    unaligned = sorted(n for n in observed if n not in vocab and n not in aliased)
    provided = set(aligned) | set(aliased.values())
    missing = sorted(v for v in set(expected) if v not in provided)
    return FactAlignment(tuple(aligned), aliased, tuple(unaligned), tuple(missing))
