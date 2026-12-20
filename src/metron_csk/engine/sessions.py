"""Sessions: opening, observed facts, reported outcomes, closing."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from metron_csk.engine.core import EngineCore
from metron_csk.engine.store_backend import ATTESTED_SOURCE
from metron_csk.mining.outcomes import FINAL_STATUS, OutcomeRow, RuntimeRows, StepRunRow
from metron_csk.store.experience import ACCEPTANCE_VALUES
from metron_csk.store.exposure import ExposureContext

_AUTONOMY_ORDER = {
    "read_only": 0,
    "user_gate": 1,
    "reversible": 2,
    "irreversible": 3,
}


class SessionTools(EngineCore):
    # 1. csk_open_session
    def open_session(
        self,
        *,
        user_subject: str,
        user_id: str,
        client_id: str,
        role: str,
        app_id: str,
        app_version: str,
        capability_digest: str,
        exposure_ctx: ExposureContext,
        agent_id: str | None = None,
        autonomy_level: int = 2,
        lang: str = "en",
    ) -> dict[str, Any]:
        digest_match = (
            not self.backend.capability_digest
            or capability_digest == self.backend.capability_digest
        )
        rec = self.backend.create_session(
            user_subject=user_subject,
            user_id=user_id,
            client_id=client_id,
            role=role,
            app_id=app_id,
            app_version=app_version,
            capability_digest=capability_digest,
            autonomy_level=autonomy_level,
            lang=lang,
            exposure_ctx=exposure_ctx,
            agent_id=agent_id,
        )
        self.backend.log_access(
            user_id=user_id,
            client_id=client_id,
            session_id=rec.session_id,
            tool_name="csk_open_session",
            entity_ids=[],
            exposure_applied="session",
        )
        msg = (
            f"Session opened for {app_id}@{app_version} (release {rec.release_id})."
            if digest_match
            else (
                f"Session opened with capability_digest mismatch "
                f"(app={capability_digest}, server={self.backend.capability_digest})."
            )
        )
        return self._envelope(
            rec,
            {
                "app_id": app_id,
                "app_version": app_version,
                "autonomy_level": autonomy_level,
                "lang": lang,
                "capability_digest_match": digest_match,
            },
            text=msg,
        )

    # 2. csk_observe
    def observe(
        self,
        session_id: str,
        observations: Mapping[str, Any],
        *,
        source: str = "app_state",
        evidence_ref: str | None = None,
        attested: bool = False,
    ) -> dict[str, Any]:
        """Record facts. ``attested`` is set by the transport, never from tool arguments."""
        if attested:
            if not evidence_ref:
                raise ValueError("Attested observations require an evidence_ref")
            source = ATTESTED_SOURCE
        elif source == ATTESTED_SOURCE:
            source = "agent"
        rec = self.backend.get_session(session_id)
        unknown_vars = [
            k for k in observations if k not in self.backend.vocabulary
        ]
        if unknown_vars:
            raise ValueError(f"Unknown state_vars in observations: {sorted(unknown_vars)}")
        self.backend.append_facts(
            session_id, observations, source=source, evidence_ref=evidence_ref
        )
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_observe",
            entity_ids=[],
            exposure_applied="session",
        )
        return self._envelope(
            rec,
            {
                "recorded_vars": sorted(observations.keys()),
                "fact_count": len(rec.facts),
            },
            text=f"Recorded {len(observations)} observation(s) in session state.",
        )

    # 17. csk_report_outcome
    def report_outcome(
        self,
        session_id: str,
        final_status: str,
        *,
        plan_id: str | None = None,
        steps: Sequence[Mapping[str, Any]] = (),
        quality: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Record how a plan of this session ended (ADR 0016). What it says is the agent's own report.

        Only a plan issued in this session can be reported, once, and only with its own steps and tools.
        Nothing is written unless the whole report is valid.
        """
        rec = self.backend.get_session(session_id)
        if plan_id is None:
            if not rec.plans:
                raise LookupError("No plan in session; call csk_plan first.")
            plan_id = list(rec.plans)[-1]
        plan_rec = rec.plans.get(plan_id)
        if plan_rec is None:
            raise KeyError(f"Unknown plan_id {plan_id!r} in session")
        if plan_rec.get("reported_status") is not None:
            raise ValueError(
                f"Plan {plan_id} was already reported as {plan_rec['reported_status']!r}; "
                "reports are not overwritten."
            )
        if final_status not in FINAL_STATUS.values():
            raise ValueError(f"final_status must be one of {sorted(FINAL_STATUS.values())}")

        planned = {str(s["step_id"]): s for s in plan_rec["steps"]}
        attempts: dict[str, int] = {}
        rows: list[StepRunRow] = []
        started_at = datetime.now(UTC).isoformat()
        for item in steps:
            step_id = str(item.get("step_id", ""))
            step = planned.get(step_id)
            if step is None:
                raise ValueError(f"Step {step_id!r} is not part of plan {plan_id}")
            tools = list(step.get("tool_names", []))
            caps = list(step.get("capability_ids", []))
            tool = item.get("tool_name")
            if tool is None and len(tools) == 1:
                tool = tools[0]
            if tool not in tools:
                raise ValueError(f"Step {step_id!r} needs tool_name, one of {tools}")
            acceptance = item.get("acceptance_result")
            if acceptance is not None and acceptance not in ACCEPTANCE_VALUES:
                raise ValueError(f"acceptance_result must be one of {ACCEPTANCE_VALUES}")
            attempts[step_id] = attempts.get(step_id, 0) + 1
            rows.append(
                StepRunRow(
                    plan_id=plan_id,
                    step_id=step_id,
                    attempt=attempts[step_id],
                    capability_id=caps[tools.index(tool)],
                    args={},
                    state_after={},
                    started_at=started_at,
                    acceptance_result=acceptance,
                )
            )
        numbers = {
            str(k): float(v)
            for k, v in (quality or {}).items()
            if isinstance(v, int | float) and not isinstance(v, bool)
        }
        self.backend.save_outcome(
            session_id, RuntimeRows((OutcomeRow(plan_id, final_status, numbers),), tuple(rows))
        )
        plan_rec["reported_status"] = final_status
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_report_outcome",
            entity_ids=[str(plan_rec["method_id"])],
            exposure_applied="session",
        )
        return self._envelope(
            rec,
            {
                "plan_id": plan_id,
                "method_id": plan_rec["method_id"],
                "final_status": final_status,
                "step_runs": len(rows),
            },
            text=f"Outcome of plan {plan_id} recorded as {final_status}.",
        )

    # 16. csk_close_session
    def close_session(self, session_id: str) -> dict[str, Any]:
        rec = self.backend.get_session(session_id)
        self.backend.close_session(session_id)
        self.backend.log_access(
            user_id=rec.user_id,
            client_id=rec.client_id,
            session_id=session_id,
            tool_name="csk_close_session",
            entity_ids=[],
            exposure_applied="session",
        )
        return self._envelope(
            rec,
            {"closed": True},
            text=f"Session {session_id} closed.",
        )
