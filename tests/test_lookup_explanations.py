"""Asking "why" must find the decision point that holds the explanation (ADR 0010).

Invented domain: nothing here may depend on what the published knowledge is about.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from metron_csk.engine import InMemoryBundleBackend, MetronEngine
from metron_csk.store.exposure import ExposureContext

RATIONALE = "Scraping removes the bitter layer and keeps the loaf usable."
HIDDEN = "Molasses masks acridity."


def _entity(eid: str, kind: str, label: str, body: dict[str, Any], **changes: Any) -> dict[str, Any]:
    entity = {
        "entity_id": eid,
        "kind": kind,
        "slug": eid.lower(),
        "version": "1.0.0",
        "status": "reviewed",
        "visibility": "public",
        "exposure": "full",
        "app_ids": ["kitchen"],
        "product_modules": [],
        "label": label,
        "summary": "",
        "body": body,
    }
    entity.update(changes)
    return entity


def _point(rationale: str) -> dict[str, Any]:
    return {
        "deliberation": {
            "before": ["serve"],
            "when": {"op": "eq", "var": "finding.probe_oven.crust", "value": "SECRET_THRESHOLD"},
            "decider": "user",
            "question": "The crust is burnt. How should it be served?",
            "rationale": rationale,
            "recommended": "scrape",
            "options": [
                {
                    "id": "scrape",
                    "label": "Scrape it",
                    "actor": "agent",
                    "arguments": {"knife": "serrated"},
                },
                {"id": "as_is", "label": "Serve as is", "actor": "agent"},
            ],
        }
    }


@pytest.fixture(params=["decision_only", "bounded", "full"])
def lookup_of(request: pytest.FixtureRequest) -> tuple[MetronEngine, str]:
    entities = [
        _entity(
            "VAR-999001",
            "variable",
            "Crust",
            {"var_name": "finding.probe_oven.crust", "value_type": "string"},
        ),
        _entity("DIA-999001", "diagnostic", "Overbaked loaf", _point(RATIONALE), exposure=request.param),
        _entity("DIA-999002", "diagnostic", "Undisclosed loaf check", _point(HIDDEN), exposure="eval_only"),
        _entity(
            "CAP-999050", "capability", "Scrape the bitter layer off the brake pads", {}, app_ids=["garage"]
        ),
        _entity("CAP-999060", "capability", "Scraping tool shared by every workshop", {}, app_ids=[]),
    ]
    entities += [
        _entity(
            f"VAR-9991{i:02d}",
            "variable",
            f"Why is the oven light {i} on",
            {"var_name": f"oven.light_{i}", "value_type": "bool"},
        )
        for i in range(30)
    ]
    engine = MetronEngine(InMemoryBundleBackend({"release_id": "test", "entities": entities}))
    opened = engine.open_session(
        user_subject="t",
        user_id="t",
        client_id="t",
        role="admin",
        app_id="kitchen",
        app_version="1",
        capability_digest="",
        exposure_ctx=ExposureContext(channel="staging", allowed_visibilities=("public",), allowed_modules=()),
    )
    return engine, str(opened["session_id"])


def _results(found: tuple[MetronEngine, str], query: str) -> list[dict[str, Any]]:
    engine, sid = found
    out = engine.lookup(sid, query, limit=5)
    data = out.get("structuredContent") or out.get("data") or out
    results: list[dict[str, Any]] = data["results"]
    return results


def _ids(found: tuple[MetronEngine, str], query: str) -> list[str]:
    return [r["entity_id"] for r in _results(found, query)]


def test_the_rationale_is_searchable(lookup_of: tuple[MetronEngine, str]) -> None:
    assert _ids(lookup_of, "bitter layer loaf usable")[0] == "DIA-999001"


def test_filler_words_do_not_decide_the_ranking(lookup_of: tuple[MetronEngine, str]) -> None:
    assert _ids(lookup_of, "why is the crust burnt")[0] in {"DIA-999001", "VAR-999001"}
    assert "DIA-999001" in _ids(lookup_of, "why is the crust burnt")[:2]


def test_an_inflected_word_still_matches(lookup_of: tuple[MetronEngine, str]) -> None:
    assert _ids(lookup_of, "removing bitter layers")[0] == "DIA-999001"


def test_the_result_carries_the_explanation(lookup_of: tuple[MetronEngine, str]) -> None:
    hit = next(r for r in _results(lookup_of, "bitter layer loaf usable") if r["entity_id"] == "DIA-999001")
    assert hit["decision"] == {
        "question": "The crust is burnt. How should it be served?",
        "rationale": RATIONALE,
        "recommended": "scrape",
        "options": [
            {"id": "scrape", "label": "Scrape it", "actor": "agent"},
            {"id": "as_is", "label": "Serve as is", "actor": "agent"},
        ],
    }


def test_a_search_never_returns_the_condition_or_the_arguments(lookup_of: tuple[MetronEngine, str]) -> None:
    text = json.dumps(_results(lookup_of, "bitter layer loaf usable"))
    assert "SECRET_THRESHOLD" not in text
    assert "serrated" not in text


def test_eval_only_knowledge_is_not_found_by_its_rationale(lookup_of: tuple[MetronEngine, str]) -> None:
    results = _results(lookup_of, "molasses acridity")
    assert "acridity" not in json.dumps(results)
    assert all("decision" not in r for r in results if r["entity_id"] == "DIA-999002")


def test_knowledge_of_another_application_is_left_out(lookup_of: tuple[MetronEngine, str]) -> None:
    assert "CAP-999050" not in _ids(lookup_of, "scrape the bitter layer off the brake pads")


def test_knowledge_for_every_application_is_kept(lookup_of: tuple[MetronEngine, str]) -> None:
    assert "CAP-999060" in _ids(lookup_of, "scraping tool shared workshop")


def test_redacted_get_explains_without_revealing_the_condition() -> None:
    from metron_csk.store.exposure import redact_entity_for_exposure

    for exposure in ("decision_only", "bounded"):
        out = redact_entity_for_exposure(
            _entity("DIA-999001", "diagnostic", "Overbaked loaf", _point(RATIONALE), exposure=exposure)
        )
        decision = out["body"]["deliberation"]
        assert decision["rationale"] == RATIONALE
        assert "when" not in decision
        assert all("arguments" not in option for option in decision["options"])


def test_eval_only_get_explains_nothing() -> None:
    from metron_csk.store.exposure import redact_entity_for_exposure

    out = redact_entity_for_exposure(
        _entity("DIA-999002", "diagnostic", "Undisclosed", _point(HIDDEN), exposure="eval_only")
    )
    assert out["body"] == {"eval_only": True}
