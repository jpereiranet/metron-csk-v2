"""A decision point may only name tools, arguments and values that the application still offers."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from metron_csk.capabilities.contract import contract_from_manifest, load_contracts
from metron_csk.deliberation_knowledge import add_deliberation_knowledge
from metron_csk.logic import StateVar, StateVocabulary, ValueType
from metron_csk.logic.deliberation import validate_deliberation
from metron_csk.store.validator import validate_release_bundle

ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE = ROOT / "knowledge"
CONTRACTS = load_contracts(KNOWLEDGE / "contracts")
APP = "camera_calibration"

VOCAB = StateVocabulary([StateVar("finding.x.value", ValueType.FLOAT)])
TOOLS = {
    "serve": {
        "params": {
            "finish": {"types": ["string"], "enum": ["plain", "glazed"]},
            "plates": {"types": ["integer"], "enum": None},
            "heat": {"types": ["null", "number"], "enum": None},
            "free": {"types": [], "enum": None},
        }
    },
    "slice": {"params": {"finish": {"types": ["string"], "enum": None}}},
}


def _spec(before: list[str] | None = None, **arguments: Any) -> dict[str, Any]:
    return {
        "before": before or ["serve"],
        "when": {"op": "gt", "var": "finding.x.value", "value": 1},
        "decider": "user",
        "question": "?",
        "options": [{"id": "a", "label": "A", "actor": "agent", "arguments": arguments}],
    }


def _codes(spec: dict[str, Any]) -> list[str]:
    return [i.code for i in validate_deliberation(spec, VOCAB, contract=TOOLS)]


@pytest.mark.parametrize(
    ("spec", "codes"),
    [
        (_spec(finish="glazed", plates=2, heat=1.5), []),
        (_spec(plates={"fact": "finding.x.value"}), []),  # known only when the decision is taken
        (_spec(heat=2), []),  # an integer is a number
        (_spec(free=[1, 2]), []),  # no declared type: anything goes
        (_spec(["grill"], finish="plain"), ["unknown_tool"]),
        (_spec(garnish="parsley"), ["unknown_argument"]),
        (_spec(plates="two"), ["invalid_argument_type"]),
        (_spec(plates=True), ["invalid_argument_type"]),
        (_spec(finish="burnt"), ["invalid_argument_value"]),
        (_spec(finish=None), ["invalid_argument_type"]),
        # Every tool the decision gates has to accept the argument.
        (_spec(["serve", "slice"], finish="plain"), []),
        (_spec(["serve", "slice"], plates=2), ["unknown_argument"]),
    ],
)
def test_what_a_decision_point_may_ask_of_a_tool(spec: dict[str, Any], codes: list[str]) -> None:
    assert _codes(spec) == codes


def test_without_a_contract_nothing_about_tools_is_checked() -> None:
    assert validate_deliberation(_spec(["grill"], garnish=1), VOCAB) == []


MANIFEST = {
    "app_id": "bakery",
    "app_version": "1.2.3",
    "capability_digest": "sha256:" + "0" * 64,
    "tools": [
        {
            "tool_name": "serve",
            "input_schema": {
                "properties": {
                    "finish": {"type": "string", "enum": ["plain", "glazed"]},
                    "heat": {"anyOf": [{"type": "number"}, {"type": "null"}], "enum": [1, 2, None]},
                    "plates": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
                    "free": {},
                }
            },
        },
        {"tool_name": "bake", "input_schema": {"type": "object"}},
    ],
}


def test_the_contract_keeps_names_types_and_accepted_values() -> None:
    contract = contract_from_manifest(MANIFEST)
    assert list(contract["tools"]) == ["bake", "serve"]  # deterministic order
    assert contract["tools"]["bake"] == {"params": {}}
    serve = contract["tools"]["serve"]["params"]
    assert serve["finish"] == {"types": ["string"], "enum": ["plain", "glazed"]}
    assert serve["heat"] == {"types": ["null", "number"], "enum": [1, 2, None]}
    assert serve["plates"] == {"types": ["integer", "null"], "enum": None}
    assert serve["free"] == {"types": [], "enum": None}
    assert (contract["app_id"], contract["app_version"]) == ("bakery", "1.2.3")


def test_contracts_are_loaded_by_application(tmp_path: Path) -> None:
    contract = json.dumps(contract_from_manifest(MANIFEST))
    (tmp_path / "bakery.tools.json").write_text(contract, encoding="utf-8")
    assert list(load_contracts(tmp_path)) == ["bakery"]
    assert "serve" in load_contracts(tmp_path)["bakery"]
    assert load_contracts(tmp_path / "missing") == {}


# --- the real decision points against the real contract ----------------------------------------------


def _bundle() -> dict[str, Any]:
    bundle = json.loads((KNOWLEDGE / "releases" / "m9_multiapp_bundle.json").read_text(encoding="utf-8"))
    add_deliberation_knowledge(bundle, KNOWLEDGE)
    return bundle


def _release_issues(bundle: dict[str, Any]) -> list[Any]:
    return validate_release_bundle(bundle, schemas_dir=ROOT / "schemas", contracts=CONTRACTS)


def _point(bundle: dict[str, Any], entity_id: str) -> dict[str, Any]:
    entity = next(e for e in bundle["entities"] if e["entity_id"] == entity_id)
    return entity["body"]["deliberation"]  # type: ignore[no-any-return]


def test_the_stored_contract_is_the_one_of_the_application() -> None:
    assert APP in CONTRACTS
    assert {"prepare_stage_05_06_dataset", "export_stage_09_profile"} <= set(CONTRACTS[APP])


def test_every_published_decision_point_passes_the_release_checks() -> None:
    assert _release_issues(_bundle()) == []


def test_every_decision_point_is_checked_against_a_contract() -> None:
    bundle = _bundle()
    for entity in bundle["entities"]:
        if "deliberation" in entity["body"]:
            assert any(a in CONTRACTS for a in entity.get("app_ids", ())), entity["entity_id"]


def _targets() -> list[tuple[str, int, str]]:
    found = []
    for entity in _bundle()["entities"]:
        spec = entity["body"].get("deliberation")
        for i, opt in enumerate((spec or {}).get("options", [])):
            found.extend((entity["entity_id"], i, key) for key in opt.get("arguments", {}))
    return found


@pytest.mark.parametrize(("entity_id", "option", "key"), _targets())
def test_renaming_an_argument_in_the_application_blocks_the_release(
    entity_id: str, option: int, key: str
) -> None:
    bundle = _bundle()
    arguments = _point(bundle, entity_id)["options"][option]["arguments"]
    arguments[f"{key}_renamed"] = arguments.pop(key)
    assert "unknown_argument" in {i.code for i in _release_issues(bundle)}


def test_removing_a_tool_from_the_application_blocks_the_release() -> None:
    bundle = _bundle()
    broken = deepcopy(CONTRACTS)
    del broken[APP]["export_stage_09_profile"]
    codes = {i.code for i in validate_release_bundle(bundle, schemas_dir=ROOT / "schemas", contracts=broken)}
    assert "unknown_tool" in codes


def test_an_argument_value_the_application_stopped_accepting_blocks_the_release() -> None:
    bundle = _bundle()
    broken = deepcopy(CONTRACTS)
    allowed = broken[APP]["prepare_stage_05_06_dataset"]["params"]["virtual_flatfield_action"]["enum"]
    allowed.remove("inject_spatial_weights")
    issues = validate_release_bundle(bundle, schemas_dir=ROOT / "schemas", contracts=broken)
    assert {i.code for i in issues} == {"invalid_argument_value"}
    assert {i.path.split(".body")[0] for i in issues}  # it points at the decision points that use it


def test_decision_points_of_an_application_without_a_contract_are_not_blocked() -> None:
    assert validate_release_bundle(_bundle(), schemas_dir=ROOT / "schemas", contracts={}) == []
