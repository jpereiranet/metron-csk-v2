"""The orders of the acting loop (ADR 0018, ADR 0019)."""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from metron_csk.engine.core import EngineCore
from metron_csk.engine.store_backend import SessionRecord
from metron_csk.logic.actor import advance as advance_acting
from metron_csk.logic.actor import start as start_acting
from metron_csk.logic.ast import extract_predicate_vars
from metron_csk.logic.method_compiler import compile_domain
from metron_csk.mining.outcomes import OutcomeRow, RuntimeRows, StepRunRow

_LOG = logging.getLogger(__name__)


class ActingTools(EngineCore):
    def _acting_domain(self, rec: SessionRecord, goal: str) -> Mapping[str, Any]:
        key = (self.backend.release_id, rec.exposure_ctx, rec.app_id, goal)
        domain = self._domains.get(key)
        if domain is None:
            entities = [
                e
                for kind in ("goal", "method", "rule", "capability")
                for e in self.backend.list_entities(
                    rec.exposure_ctx, kind=kind, include_unredacted_internal=True
                )
            ]
            domain = compile_domain(entities, self.backend.vocabulary, app_id=rec.app_id, goal=goal)
            self._domains[key] = domain
        return domain

    def advance(
        self,
        session_id: str,
        *,
        goal: str | None = None,
        state: Mapping[str, Any] | None = None,
        event: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Next order of the acting loop (ADR 0018). ``state`` is ``None`` to start a run.

        The domain is compiled from the goals and methods of the release (ADR 0019).
        """
        rec = self.backend.get_session(session_id)
        vocab = self.backend.vocabulary
        event = dict(event or {})
        target = goal if state is None else state.get("goal")
        if not target:
            raise ValueError("A goal is required to start a run")
        domain = self._acting_domain(rec, str(target))
        try:
            if state is None:
                reply = start_acting(domain, vocab, str(target), event.get("facts"))
            else:
                reply = advance_acting(domain, vocab, state, event)
        except (KeyError, IndexError, TypeError, AttributeError, StopIteration) as exc:
            raise ValueError(f"Malformed acting state or event: {exc!r}") from exc
        order = reply["order"]
        now = datetime.now(UTC).isoformat()
        for run in reply["state"].get("log") or []:
            for item in run["steps"]:
                item.setdefault("at", now)
        if order["kind"] in ("done", "failed", "error"):
            try:
                self._record_runs(session_id, domain, reply["state"])
            except Exception:  # the experience is secondary: never lose the order because of it
                _LOG.exception("Could not record the runs of session %s", session_id)
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_advance",
            entity_ids=[],
            exposure_applied="decision_only",
        )
        return self._envelope(rec, reply, text=f"Next order: {order['kind']}.")

    def _record_runs(self, session_id: str, domain: Mapping[str, Any], state: dict[str, Any]) -> None:
        """Keep each method tried as one execution of that method (ADR 0019).

        Like any outcome sent by an agent, it says what the application reported (ADR 0016). No arguments
        or state are stored: they hold paths.
        """
        rec = self.backend.get_session(session_id)
        conditions = [t["done"] for t in domain["tasks"].values() if "done" in t]
        relevant = {var for condition in conditions for var in extract_predicate_vars(condition)}
        quality = {
            name: float(value)
            for name, value in state["facts"].items()
            if name in relevant and isinstance(value, int | float) and not isinstance(value, bool)
        }
        for run in state["log"]:
            methods = domain["tasks"].get(run["task"], {}).get("methods", [])
            method = next((m for m in methods if m["id"] == run["method"]), None)
            if method is None:
                continue
            plan_id = str(uuid.uuid4())
            status = run["result"] or "abandoned"
            planned = [
                {"step_id": s["step_id"], "tool_names": [s["do"]], "capability_ids": [s["capability"]]}
                for s in method["steps"]
                if "do" in s
            ]
            rows: list[StepRunRow] = []
            for position, item in enumerate(run["steps"]):
                step = method["steps"][item["index"]]
                if "do" not in step:
                    continue
                # Acceptance is the observed condition of the goal, judged after the last step.
                last = position == len(run["steps"]) - 1
                verdict = {"completed": "passed", "failed": "failed"}.get(status) if last else None
                rows.append(
                    StepRunRow(
                        plan_id=plan_id,
                        step_id=step["step_id"],
                        attempt=1,
                        capability_id=step["capability"],
                        args={},
                        state_after={},
                        started_at=item["at"],
                        acceptance_result=verdict,
                    )
                )
            self.backend.save_plan(
                session_id,
                {
                    "plan_id": plan_id,
                    "method_id": method["entity_id"],
                    "method_version": method["version"],
                    "goal_id": run["task"],
                    "steps": planned,
                    "plan_hash": hashlib.sha256(plan_id.encode()).hexdigest(),
                    # Not simulated: the actor decides step by step.
                    "verdict": "inconclusive",
                    "verdict_detail": {"origin": "actor"},
                    "reported_status": status,
                },
            )
            self.backend.save_outcome(
                session_id, RuntimeRows((OutcomeRow(plan_id, status, quality),), tuple(rows))
            )
            self.backend.log_access(
                user_id=rec.user_id,
                client_id=rec.client_id,
                session_id=session_id,
                tool_name="csk_advance",
                entity_ids=[method["entity_id"]],
                exposure_applied="session",
            )
        state["log"] = []
