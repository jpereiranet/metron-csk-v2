"""MCP server exposing the 16 Metron CSK v2 agent tools in canonical English (M6)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from metron_csk.api.auth import AuthenticatedIdentity
from metron_csk.engine.service import MetronEngine

_READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

_SERVER_INSTRUCTIONS = (
    "Metron CSK v2 knowledge, rules, and procedures service for autonomous imaging "
    "laboratory agents. Always call csk_open_session first, record app facts with "
    "csk_observe, discover goals/methods with csk_find_procedure, plan with csk_plan, "
    "verify steps with csk_check_step, evaluate compliance fail-closed with csk_evaluate, "
    "and explain decisions with csk_explain."
)


def create_mcp_server(
    engine: MetronEngine,
    identity_provider: Callable[[], AuthenticatedIdentity],
) -> MCPServer:
    """Create an MCPServer instance wired to ``MetronEngine`` and caller identity."""
    mcp = MCPServer("Metron CSK v2", instructions=_SERVER_INSTRUCTIONS)

    @mcp.tool()
    def csk_open_session(
        app_id: str,
        app_version: str,
        capability_digest: str = "",
        agent_id: str | None = None,
        autonomy_level: int = 2,
        lang: str = "en",
    ) -> dict[str, Any]:
        """Open a tracked laboratory agent session bound to user, client, and release."""
        ident = identity_provider()
        return engine.open_session(
            user_subject=ident.user_subject,
            user_id=ident.user_id,
            client_id=ident.client_id,
            role=ident.role,
            app_id=app_id,
            app_version=app_version,
            capability_digest=capability_digest,
            exposure_ctx=ident.to_exposure_context(),
            agent_id=agent_id,
            autonomy_level=autonomy_level,
            lang=lang,
        )

    @mcp.tool()
    def csk_observe(
        session_id: str,
        observations: dict[str, Any],
        source: str = "app_state",
        evidence_ref: str | None = None,
    ) -> dict[str, Any]:
        """Record observed state_vars facts into the active session."""
        return engine.observe(
            session_id, observations, source=source, evidence_ref=evidence_ref
        )

    @mcp.tool(annotations=_READ_ONLY)
    def csk_find_procedure(
        session_id: str,
        query: str,
        app_id: str | None = None,
        lang: str | None = None,
        limit: int = 5,
        detail_level: str = "standard",
    ) -> dict[str, Any]:
        """Find matching goals and methods using hybrid FTS + trigram + graph RRF search."""
        return engine.find_procedure(
            session_id,
            query,
            app_id=app_id,
            lang=lang,
            limit=limit,
            detail_level=detail_level,
        )

    @mcp.tool()
    def csk_plan(
        session_id: str,
        target_id: str,
        autonomy_level: int | None = None,
        lang: str | None = None,
        detail_level: str = "standard",
    ) -> dict[str, Any]:
        """Instantiate an executable plan for a GOL-* or MTH-* and simulate its effects."""
        return engine.plan(
            session_id,
            target_id,
            autonomy_level=autonomy_level,
            lang=lang,
            detail_level=detail_level,
        )

    @mcp.tool(annotations=_READ_ONLY)
    def csk_next_actions(
        session_id: str,
        plan_id: str | None = None,
        lang: str | None = None,
    ) -> dict[str, Any]:
        """Return the next ready step(s) for the active plan given observed session facts."""
        return engine.next_actions(session_id, plan_id=plan_id, lang=lang)

    @mcp.tool(annotations=_READ_ONLY)
    def csk_validate_plan(
        session_id: str,
        plan_id: str | None = None,
        steps: list[dict[str, Any]] | None = None,
        method_id: str | None = None,
    ) -> dict[str, Any]:
        """Validate a plan against vocabulary, guards, safety rules, and effect simulation."""
        return engine.validate_plan(
            session_id, plan_id=plan_id, steps=steps, method_id=method_id
        )

    @mcp.tool(annotations=_READ_ONLY)
    def csk_check_step(
        session_id: str,
        step_id: str,
        plan_id: str | None = None,
        tool_name: str | None = None,
    ) -> dict[str, Any]:
        """Check pre-step guards and safety/precondition rules before running a tool."""
        return engine.check_step(
            session_id, step_id, plan_id=plan_id, tool_name=tool_name
        )

    @mcp.tool(annotations=_READ_ONLY)
    def csk_evaluate(
        session_id: str,
        standard_id: str | None = None,
        rule_ids: list[str] | None = None,
        metrics: dict[str, Any] | None = None,
        lang: str | None = None,
    ) -> dict[str, Any]:
        """Evaluate compliance/safety rules fail-closed (PASS | FAIL | INCONCLUSIVE)."""
        return engine.evaluate(
            session_id,
            standard_id=standard_id,
            rule_ids=rule_ids,
            metrics=metrics,
            lang=lang,
        )

    @mcp.tool(annotations=_READ_ONLY)
    def csk_interpret(
        session_id: str,
        metrics: dict[str, Any] | None = None,
        lang: str | None = None,
    ) -> dict[str, Any]:
        """Interpret measured metrics against acceptance, interpretation, and safety rules."""
        return engine.interpret(session_id, metrics=metrics, lang=lang)

    @mcp.tool(annotations=_READ_ONLY)
    def csk_diagnose(
        session_id: str,
        query: str,
        lang: str | None = None,
        limit: int = 5,
    ) -> dict[str, Any]:
        """Retrieve ranked diagnostic hypotheses, discriminating checks, and remedies."""
        return engine.diagnose(session_id, query, lang=lang, limit=limit)

    @mcp.tool(annotations=_READ_ONLY)
    def csk_report(
        session_id: str,
        template_id: str = "RPT-000001",
        lang: str | None = None,
    ) -> dict[str, Any]:
        """Generate a structured findings and limitations report from session facts."""
        return engine.report(session_id, template_id=template_id, lang=lang)

    @mcp.tool(annotations=_READ_ONLY)
    def csk_lookup(
        session_id: str,
        query: str,
        kind: str | None = None,
        lang: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Search entities and distilled literature passages in the active release.

        A result with decision carries a question the user may be asked, the rationale behind it
        and the options: it is the answer to why something is done or recommended. The knowledge is
        written in English, so phrase the query in English whatever language the user speaks.
        """
        return engine.lookup(
            session_id, query, kind=kind, lang=lang, limit=limit
        )

    @mcp.tool(annotations=_READ_ONLY)
    def csk_get(
        session_id: str,
        entity_id: str,
        detail_level: str = "standard",
        lang: str | None = None,
    ) -> dict[str, Any]:
        """Retrieve an entity by ID, or a distilled literature document by its DOC-* id."""
        return engine.get(
            session_id, entity_id, detail_level=detail_level, lang=lang
        )

    @mcp.tool(annotations=_READ_ONLY)
    def csk_describe_vocabulary(
        session_id: str,
        var_names: list[str] | None = None,
    ) -> dict[str, Any]:
        """Describe closed-vocabulary state_vars (types, units, domains, sources)."""
        return engine.describe_vocabulary(session_id, var_names=var_names)

    @mcp.tool(annotations=_READ_ONLY)
    def csk_explain(
        session_id: str,
        rule_id: str | None = None,
        plan_id: str | None = None,
        lang: str | None = None,
    ) -> dict[str, Any]:
        """Explain a rule evaluation or plan decision with claim provenance."""
        return engine.explain(
            session_id, rule_id=rule_id, plan_id=plan_id, lang=lang
        )

    @mcp.tool()
    def csk_report_outcome(
        session_id: str,
        final_status: str,
        plan_id: str | None = None,
        steps: list[dict[str, Any]] | None = None,
        quality: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        """Report how a plan ended: completed, failed or abandoned. Call once, when execution stops.

        steps: the plan steps actually run, in order, as {step_id, tool_name, acceptance_result};
        tool_name is needed only when the step allows several, and acceptance_result (passed, failed,
        not_applicable) only when the step was really checked. quality: numeric results of the run.
        """
        return engine.report_outcome(
            session_id, final_status, plan_id=plan_id, steps=steps or [], quality=quality
        )

    @mcp.tool()
    def csk_close_session(session_id: str) -> dict[str, Any]:
        """Close the active session and record final access log entry."""
        return engine.close_session(session_id)

    return mcp
