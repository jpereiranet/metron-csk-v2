"""Capability ids do not move when an application gains or changes tools."""

from metron_csk.capabilities.identity import update_registry


def _manifest(*tools: tuple[str, str]) -> dict[str, object]:
    return {"app_id": "bakery", "tools": [{"tool_name": n, "description": d} for n, d in tools]}


def test_a_new_tool_does_not_move_the_ids_of_the_others() -> None:
    first = _manifest(("knead", "Knead."), ("prove", "Prove."))
    registry = {"oven": {"bake": {"id": "CAP-000003", "version": "1.0.0"}}}
    update_registry(registry, first, None)
    before = {name: entry["id"] for name, entry in registry["bakery"].items()}

    second = _manifest(("autolyse", "Rest."), ("knead", "Knead."), ("prove", "Prove for longer."))
    added, changed = update_registry(registry, second, first)

    ids = [entry["id"] for tools in registry.values() for entry in tools.values()]
    assert (added, changed) == (["autolyse"], ["prove"])
    assert {name: registry["bakery"][name]["id"] for name in before} == before
    assert len(ids) == len(set(ids))
    assert registry["bakery"]["prove"]["version"] == "1.1.0"
    assert registry["bakery"]["knead"]["version"] == "1.0.0"
