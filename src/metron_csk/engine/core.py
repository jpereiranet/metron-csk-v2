"""What every group of tools shares: the backend, the reply envelope and localisation."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from metron_csk.engine.store_backend import KnowledgeBackend, SessionRecord
from metron_csk.store.exposure import ExposureContext


class EngineCore:
    def __init__(self, backend: KnowledgeBackend) -> None:
        self.backend = backend
        # Compiled acting domains. A published release does not change, and the service reads a new
        # one only when it restarts. The exposure context is part of the key: it decides what is read.
        self._domains: dict[tuple[str, ExposureContext, str, str], Mapping[str, Any]] = {}

    def _envelope(
        self,
        session: SessionRecord | None,
        payload: dict[str, Any],
        *,
        text: str,
        user_text: str | None = None,
        detail_level: str = "standard",
    ) -> dict[str, Any]:
        out: dict[str, Any] = {
            "release_id": self.backend.release_id,
            "capability_digest": (
                session.capability_digest if session else self.backend.capability_digest
            ),
            "detail_level": detail_level,
            "text": text,
            "user_text": user_text if user_text is not None else text,
        }
        if session is not None:
            out["session_id"] = session.session_id
        out.update(payload)
        return out

    def _localize_field(
        self,
        entity: Mapping[str, Any],
        field_name: str,
        lang: str,
        fallback_en: str,
    ) -> tuple[str, str]:
        if lang == "en":
            return fallback_en, fallback_en
        tr = self.backend.get_translation(
            str(entity["entity_id"]), str(entity["version"]), field_name, lang
        )
        return fallback_en, (tr if tr is not None else fallback_en)

    def _cap_tool_name(self, ctx: ExposureContext, cap_id: str) -> str:
        cap = self.backend.get_entity(ctx, cap_id, include_unredacted_internal=True)
        if cap is not None and isinstance(cap.get("body"), Mapping):
            return str(cap["body"].get("tool_name", cap_id))
        return cap_id
