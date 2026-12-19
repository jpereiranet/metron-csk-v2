"""Application-side conductor of the Metron acting loop (ADR 0018).

The conductor runs commands and hands questions back to the caller. It decides nothing: ``decide`` is the
knowledge service. No dependencies, so any application can install it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

__all__ = ["Conductor", "Decide", "Execute"]

Reply = Mapping[str, Any]
"""``{"state": {...}, "order": {...}}``."""
Decide = Callable[[Mapping[str, Any] | None, Mapping[str, Any]], Reply]
"""``decide(state, event)``; ``state`` is ``None`` for the ``start`` event."""
Execute = Callable[[str, Mapping[str, Any]], Mapping[str, Any]]
"""``execute(command, args)`` returning ``{"ok": bool, "facts": {...}}``."""


class Conductor:
    """One run at a time. Not thread safe: the application serialises its calls.

    Every method returns the order that stops the loop: ``ask``, ``done``, ``failed`` or ``error``.
    If ``decide`` or ``execute`` raises, nothing is lost: ``resume`` picks up where it stopped. An
    ``execute`` that raised is run again, so a command that is not repeatable must report
    ``{"ok": False}`` instead of raising.
    """

    def __init__(
        self,
        decide: Decide,
        execute: Execute,
        save: Callable[[Mapping[str, Any]], None] | None = None,
    ) -> None:
        self._decide = decide
        self._execute = execute
        self._save = save
        self._state: Mapping[str, Any] | None = None
        self._order: Mapping[str, Any] | None = None
        self._unsent: Mapping[str, Any] | None = None

    @property
    def state(self) -> Mapping[str, Any] | None:
        return self._state

    def restore(self, state: Mapping[str, Any]) -> None:
        """Continue a saved run; ``resume`` then carries out its pending order."""
        self._state, self._order, self._unsent = state, state.get("pending"), None

    def start(self, goal: str, facts: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        self._state, self._order = None, None
        self._unsent = {"type": "start", "goal": goal, "facts": dict(facts or {})}
        return self.resume()

    def answer(self, value: Any) -> Mapping[str, Any]:
        if not self._order or self._order["kind"] != "ask":
            raise ValueError("There is no pending question")
        self._unsent = {"type": "answer", "value": value}
        return self.resume()

    def external_change(
        self,
        facts: Mapping[str, Any] | None = None,
        invalidates: tuple[str, ...] = (),
    ) -> Mapping[str, Any]:
        """The application changed outside the loop, for example by the user in its interface."""
        if self._state is None:
            raise ValueError("There is no run")
        self._unsent = {
            "type": "external_change",
            "facts": dict(facts or {}),
            "invalidates": list(invalidates),
        }
        return self.resume()

    def resume(self) -> Mapping[str, Any]:
        while True:
            if self._unsent is not None:
                reply = self._decide(self._state, self._unsent)
                self._state, self._order, self._unsent = reply["state"], reply["order"], None
                if self._save is not None:
                    self._save(reply["state"])
            order = self._order
            if order is None:
                raise ValueError("There is no run")
            if order["kind"] != "command":
                return order
            outcome = self._execute(order["command"], order.get("args") or {})
            self._unsent = {
                "type": "result",
                "ok": bool(outcome.get("ok", False)),
                "facts": dict(outcome.get("facts") or {}),
            }
