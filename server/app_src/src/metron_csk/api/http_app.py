"""FastAPI HTTP service exposing Metron CSK v2 authentication and the 16 csk_* tools (M6)."""

import os
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from pydantic import BaseModel, Field

from metron_csk.api.auth import AuthenticatedIdentity, AuthenticationError, AuthManager
from metron_csk.api.rate_limit import RateLimiter, RateLimitExceeded
from metron_csk.engine.service import MetronEngine


class LoginRequest(BaseModel):
    username: str
    password: str
    # Desktop clients send only username and password; the deployment supplies the client id.
    client_id: str = Field(
        default_factory=lambda: os.environ.get("METRON_CSK_DEFAULT_CLIENT_ID", "camera_calibration-mcp")
    )
    channel: str = "production"


class ProtocolRecommendRequest(BaseModel):
    app_id: str
    conditions: dict[str, Any] = Field(default_factory=dict)
    env: str | None = None
    client_id: str | None = None
    lang: str = "en"


class ComplianceAuditRequest(BaseModel):
    standard_id: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] | None = None
    validated_plan_hash: str | None = None
    env: str | None = None
    client_id: str | None = None
    lang: str = "en"


class DiagnosticsInferRequest(BaseModel):
    symptoms: list[str] = Field(default_factory=list)
    env: str | None = None
    client_id: str | None = None
    lang: str = "en"


def create_http_app(
    engine: MetronEngine,
    auth_manager: AuthManager,
    *,
    rate_limiter: RateLimiter | None = None,
) -> FastAPI:
    """Create the authenticated FastAPI application for Metron CSK v2."""
    app = FastAPI(title="Metron CSK v2", version="2.0.0")
    limiter = rate_limiter or RateLimiter()

    def require_identity(
        authorization: Annotated[str | None, Header()] = None,
    ) -> AuthenticatedIdentity:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing Bearer token",
            )
        token = authorization.split(" ", 1)[1].strip()
        try:
            ident = auth_manager.verify_token(token)
        except AuthenticationError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(exc),
            ) from exc
        try:
            limiter.check(f"{ident.client_id}:{ident.user_subject}")
        except RateLimitExceeded as exc:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=str(exc),
            ) from exc
        return ident

    @app.get("/health")
    @app.get("/v1/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "release_id": engine.backend.release_id,
            "capability_digest": engine.backend.capability_digest,
        }

    @app.post("/v1/auth/login")
    def login(body: LoginRequest) -> dict[str, Any]:
        try:
            token, ident = auth_manager.authenticate(
                user_subject=body.username,
                password=body.password,
                client_id=body.client_id,
                channel=body.channel,
            )
        except AuthenticationError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(exc),
            ) from exc
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": auth_manager.token_ttl_seconds,
            "user": ident.user_subject,
            "user_id": ident.user_id,
            "client_id": ident.client_id,
            "role": ident.role,
            "channel": ident.channel,
            "default_channel": ident.channel,
            "allowed_visibilities": list(ident.allowed_visibilities),
            "allowed_modules": list(ident.allowed_modules),
        }

    @app.get("/v1/auth/me")
    def me(
        ident: Annotated[AuthenticatedIdentity, Depends(require_identity)],
    ) -> dict[str, Any]:
        return {
            "user": ident.user_subject,
            "user_id": ident.user_id,
            "client_id": ident.client_id,
            "role": ident.role,
            "channel": ident.channel,
            "allowed_visibilities": list(ident.allowed_visibilities),
            "allowed_modules": list(ident.allowed_modules),
        }

    @app.post("/v1/tools/{tool_name}")
    def call_tool(
        tool_name: str,
        payload: dict[str, Any],
        ident: Annotated[AuthenticatedIdentity, Depends(require_identity)],
        x_metron_fact_origin: Annotated[str | None, Header()] = None,
    ) -> dict[str, Any]:
        ctx = ident.to_exposure_context()
        try:
            if tool_name != "csk_open_session":
                owner = engine.backend.get_session(str(payload["session_id"]))
                if (owner.user_id, owner.client_id) != (ident.user_id, ident.client_id):
                    # Same answer as an unknown id: do not reveal that the session exists.
                    raise KeyError("Unknown session_id")
            if tool_name == "csk_open_session":
                return engine.open_session(
                    user_subject=ident.user_subject,
                    user_id=ident.user_id,
                    client_id=ident.client_id,
                    role=ident.role,
                    app_id=str(payload["app_id"]),
                    app_version=str(payload["app_version"]),
                    capability_digest=str(payload.get("capability_digest", "")),
                    exposure_ctx=ctx,
                    agent_id=payload.get("agent_id"),
                    autonomy_level=int(payload.get("autonomy_level", 2)),
                    lang=str(payload.get("lang", "en")),
                )
            if tool_name == "csk_observe":
                return engine.observe(
                    str(payload["session_id"]),
                    dict(payload["observations"]),
                    source=str(payload.get("source", "app_state")),
                    evidence_ref=payload.get("evidence_ref"),
                    # Transport-level only: tool arguments come from the agent (ADR 0007).
                    attested=x_metron_fact_origin == "app",
                )
            if tool_name == "csk_find_procedure":
                return engine.find_procedure(
                    str(payload["session_id"]),
                    str(payload["query"]),
                    app_id=payload.get("app_id"),
                    lang=payload.get("lang"),
                    limit=int(payload.get("limit", 5)),
                    detail_level=str(payload.get("detail_level", "standard")),
                )
            if tool_name == "csk_plan":
                return engine.plan(
                    str(payload["session_id"]),
                    str(payload["target_id"]),
                    autonomy_level=payload.get("autonomy_level"),
                    lang=payload.get("lang"),
                    detail_level=str(payload.get("detail_level", "standard")),
                )
            if tool_name == "csk_next_actions":
                return engine.next_actions(
                    str(payload["session_id"]),
                    plan_id=payload.get("plan_id"),
                    lang=payload.get("lang"),
                )
            if tool_name == "csk_validate_plan":
                return engine.validate_plan(
                    str(payload["session_id"]),
                    plan_id=payload.get("plan_id"),
                    steps=payload.get("steps"),
                    method_id=payload.get("method_id"),
                )
            if tool_name == "csk_check_step":
                return engine.check_step(
                    str(payload["session_id"]),
                    str(payload["step_id"]),
                    plan_id=payload.get("plan_id"),
                    tool_name=payload.get("tool_name"),
                )
            if tool_name == "csk_evaluate":
                return engine.evaluate(
                    str(payload["session_id"]),
                    standard_id=payload.get("standard_id"),
                    rule_ids=payload.get("rule_ids"),
                    metrics=payload.get("metrics"),
                    lang=payload.get("lang"),
                )
            if tool_name == "csk_interpret":
                return engine.interpret(
                    str(payload["session_id"]),
                    metrics=payload.get("metrics"),
                    lang=payload.get("lang"),
                )
            if tool_name == "csk_diagnose":
                return engine.diagnose(
                    str(payload["session_id"]),
                    str(payload["query"]),
                    lang=payload.get("lang"),
                    limit=int(payload.get("limit", 5)),
                )
            if tool_name == "csk_deliberate":
                return engine.deliberate(
                    str(payload["session_id"]),
                    str(payload["action"]),
                    observations=payload.get("observations"),
                    resolutions=payload.get("resolutions"),
                    autonomous=payload.get("autonomous") is True,
                )
            if tool_name == "csk_advance":
                return engine.advance(
                    str(payload["session_id"]),
                    goal=payload.get("goal"),
                    state=payload.get("state"),
                    event=payload.get("event"),
                )
            if tool_name == "csk_report":
                return engine.report(
                    str(payload["session_id"]),
                    template_id=str(payload.get("template_id", "RPT-000001")),
                    lang=payload.get("lang"),
                )
            if tool_name == "csk_lookup":
                return engine.lookup(
                    str(payload["session_id"]),
                    str(payload["query"]),
                    kind=payload.get("kind"),
                    lang=payload.get("lang"),
                    limit=int(payload.get("limit", 10)),
                )
            if tool_name == "csk_get":
                return engine.get(
                    str(payload["session_id"]),
                    str(payload["entity_id"]),
                    detail_level=str(payload.get("detail_level", "standard")),
                    lang=payload.get("lang"),
                )
            if tool_name == "csk_describe_vocabulary":
                return engine.describe_vocabulary(
                    str(payload["session_id"]),
                    var_names=payload.get("var_names"),
                )
            if tool_name == "csk_explain":
                return engine.explain(
                    str(payload["session_id"]),
                    rule_id=payload.get("rule_id"),
                    plan_id=payload.get("plan_id"),
                    lang=payload.get("lang"),
                )
            if tool_name == "csk_report_outcome":
                return engine.report_outcome(
                    str(payload["session_id"]),
                    str(payload["final_status"]),
                    plan_id=payload.get("plan_id"),
                    steps=list(payload.get("steps") or []),
                    quality=payload.get("quality"),
                )
            if tool_name == "csk_close_session":
                return engine.close_session(str(payload["session_id"]))
        except (KeyError, LookupError) as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown tool {tool_name!r}",
        )

    def _with_ephemeral_session(
        ident: AuthenticatedIdentity,
        app_id: str,
        fn: Callable[[str], dict[str, Any]],
        *,
        lang: str = "en",
    ) -> dict[str, Any]:
        opened = engine.open_session(
            user_subject=ident.user_subject,
            user_id=ident.user_id,
            client_id=ident.client_id,
            role=ident.role,
            app_id=app_id,
            app_version="0.1.0",
            capability_digest="",
            exposure_ctx=ident.to_exposure_context(),
            lang=lang,
        )
        sid = str(opened["session_id"])
        try:
            return fn(sid)
        finally:
            engine.close_session(sid)

    # Compatible REST KaaS /v1/* endpoints for desktop app RemoteKnowledgeMcpClient
    @app.get("/v1/search")
    def compat_search(
        ident: Annotated[AuthenticatedIdentity, Depends(require_identity)],
        q: str = Query(..., min_length=1),
        limit: int = Query(10, ge=1, le=50),
        lang: str = Query("en"),
    ) -> dict[str, Any]:
        return _with_ephemeral_session(
            ident,
            "camera_calibration",
            lambda sid: engine.lookup(sid, q, lang=lang, limit=limit),
            lang=lang,
        )

    @app.get("/v1/entities/{entity_id}")
    def compat_entity(
        entity_id: str,
        ident: Annotated[AuthenticatedIdentity, Depends(require_identity)],
        lang: str = Query("en"),
    ) -> dict[str, Any]:
        try:
            return _with_ephemeral_session(
                ident,
                "camera_calibration",
                lambda sid: engine.get(sid, entity_id, lang=lang),
                lang=lang,
            )
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @app.get("/v1/documents/{document_id}/sections/{anchor_id}")
    def compat_document_section(
        document_id: str,
        anchor_id: str,
        ident: Annotated[AuthenticatedIdentity, Depends(require_identity)],
        lang: str = Query("en"),
    ) -> dict[str, Any]:
        if not document_id.startswith("DOC-"):  # older clients address entities through this route
            try:
                return _with_ephemeral_session(
                    ident,
                    "camera_calibration",
                    lambda sid: engine.get(sid, document_id, lang=lang),
                    lang=lang,
                )
            except LookupError as exc:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        doc = engine.backend.get_document(ident.to_exposure_context(), document_id)
        section = next(
            (s for s in (doc or {}).get("sections", []) if s["anchor_id"] == anchor_id), None
        )
        if doc is None or section is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Section {document_id}#{anchor_id} not found or not accessible",
            )
        return {
            "document_id": document_id,
            "version": doc["version"],
            "citation": doc["citation"],
            "verification_level": doc["verification_level"],
            **section,
        }

    @app.get("/v1/ui-help")
    def compat_ui_help(
        app_id: str,
        panel_id: str,
        control_id: str,
        ident: Annotated[AuthenticatedIdentity, Depends(require_identity)],
        lang: str = Query("en"),
    ) -> dict[str, Any]:
        query = f"{panel_id} {control_id}".strip()
        return _with_ephemeral_session(
            ident,
            app_id,
            lambda sid: engine.lookup(sid, query, lang=lang, limit=5),
            lang=lang,
        )

    @app.post("/v1/protocols/recommend")
    def compat_recommend_protocol(
        req: ProtocolRecommendRequest,
        ident: Annotated[AuthenticatedIdentity, Depends(require_identity)],
    ) -> dict[str, Any]:
        query = str(req.conditions.get("query") or req.conditions.get("goal") or req.app_id)
        return _with_ephemeral_session(
            ident,
            req.app_id,
            lambda sid: engine.find_procedure(sid, query, app_id=req.app_id, lang=req.lang),
            lang=req.lang,
        )

    @app.post("/v1/plans/validate")
    def compat_validate_plan(
        plan: dict[str, Any],
        ident: Annotated[AuthenticatedIdentity, Depends(require_identity)],
    ) -> dict[str, Any]:
        try:
            return _with_ephemeral_session(
                ident,
                str(plan.get("app_id", "camera_calibration")),
                lambda sid: engine.validate_plan(
                    sid,
                    method_id=plan.get("method_id"),
                    steps=plan.get("steps"),
                ),
            )
        except (KeyError, LookupError) as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    @app.post("/v1/compliance/audit")
    def compat_audit_compliance(
        req: ComplianceAuditRequest,
        ident: Annotated[AuthenticatedIdentity, Depends(require_identity)],
    ) -> dict[str, Any]:
        merged = {**(req.metadata or {}), **req.metrics}
        return _with_ephemeral_session(
            ident,
            "camera_calibration",
            lambda sid: engine.evaluate(
                sid, standard_id=req.standard_id, metrics=merged, lang=req.lang
            ),
            lang=req.lang,
        )

    @app.post("/v1/diagnostics/infer")
    def compat_infer_diagnostics(
        req: DiagnosticsInferRequest,
        ident: Annotated[AuthenticatedIdentity, Depends(require_identity)],
    ) -> dict[str, Any]:
        query = " ".join(req.symptoms) or "diagnostic"
        return _with_ephemeral_session(
            ident,
            "camera_calibration",
            lambda sid: engine.diagnose(sid, query, lang=req.lang),
            lang=req.lang,
        )

    return app
