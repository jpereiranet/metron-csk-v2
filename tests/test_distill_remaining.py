"""Regression: a module the primary extractor cannot produce falls back to the second model."""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from distill_remaining import extract_record  # noqa: E402

from metron_csk.distill.openrouter import DistillationConfig  # noqa: E402
from metron_csk.distill.prepare import PreparedDocument  # noqa: E402

CFG = DistillationConfig.from_yaml(ROOT / "config/distill_models.yaml")
FALLBACK = "openai/gpt-5-mini"


def _run(monkeypatch: pytest.MonkeyPatch, fallback: str | None) -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr("distill_remaining.build_p1_messages", lambda *a, **k: [])

    def transport(payload: Mapping[str, Any]) -> dict[str, Any]:
        name = payload["response_format"]["json_schema"]["name"]
        calls.append((name, payload["model"]))
        broken = name == "dr_module_b" and payload["model"] == CFG.extractor_model
        content = '{"symbols": [' if broken else json.dumps({"ok": True})
        return {"choices": [{"message": {"content": content}}]}

    prepared = PreparedDocument.__new__(PreparedDocument)
    object.__setattr__(prepared, "source_id", "SRC-TEST")
    object.__setattr__(prepared, "input_sha256", "0" * 64)
    extract_record(
        prepared,
        CFG,
        transport,
        {},
        supports_temperature=False,
        cache_dir=None,
        run_log_path=None,
        fallback_model=fallback,
    )
    return calls


def test_only_the_failing_module_uses_the_fallback_model(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _run(monkeypatch, FALLBACK)
    assert {name for name, model in calls if model == FALLBACK} == {"dr_module_b"}


def test_without_a_fallback_the_failure_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError):
        _run(monkeypatch, None)
