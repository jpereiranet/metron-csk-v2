"""Per-item aggregation of gate outcomes (design F0)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from metron_csk.distill.gates import Gate1Issue
from metron_csk.distill.items import coverage, evaluate_items, grade, resolve_audit_ref
from tests.test_distill import _valid_dr


def _issue(ref: str, code: str) -> Gate1Issue:
    return Gate1Issue(item_ref=ref, code=code, message="x")


def _by_ref(records: list[Any]) -> dict[str, Any]:
    return {r.item_ref: r for r in records}


def test_only_the_failing_item_is_excluded() -> None:
    dr = _valid_dr()
    records, _ = evaluate_items(dr, [_issue("module_e.claims[0].evidence[0]", "quote_not_verbatim")])
    by = _by_ref(records)
    assert by["module_e.claims[0]"].g1 == "fail"
    others = [r for r in records if r.item_ref != "module_e.claims[0]"]
    assert others and all(r.g1 == "pass" for r in others)
    assert by["module_e.claims[0]"].accepted(require_audit=False) is False


def test_page_adjusted_is_accepted_and_nonblocking_codes_do_not_fail() -> None:
    dr = _valid_dr()
    records, _ = evaluate_items(
        dr,
        [
            _issue("module_e.claims[0].evidence[0]", "page_adjusted"),
            _issue("module_c.parameters[0]", "unit_unresolved"),
        ],
    )
    by = _by_ref(records)
    assert by["module_e.claims[0]"].g1 == "adjusted"
    assert by["module_e.claims[0]"].accepted(require_audit=False)
    assert by["module_c.parameters[0]"].g1 == "pass"


def test_unaudited_is_excluded_in_strict_mode_only() -> None:
    records, _ = evaluate_items(_valid_dr(), [])
    assert all(r.accepted(require_audit=False) for r in records)
    assert not any(r.accepted(require_audit=True) for r in records)


def test_audit_verdicts_map_by_index_and_key_and_worst_wins() -> None:
    dr = _valid_dr()
    key = dr["module_e"]["claims"][0]["claim_key"]
    verdicts = [
        {"item_ref": "module_e.claims[0]", "verdict": "supported"},
        {"item_ref": f"module_e.claims[{key}] some text", "verdict": "wrong_value"},
    ]
    records, stats = evaluate_items(dr, [], audit_verdicts=verdicts)
    assert _by_ref(records)["module_e.claims[0]"].g2 == "rejected"
    assert stats["audit_resolved"] == 2 and stats["audit_unresolved"] == 0
    _, stats2 = evaluate_items(
        dr, [], audit_verdicts=[{"item_ref": "module_e.claims[ghost]", "verdict": "supported"}]
    )
    assert stats2["audit_unresolved"] == 1


def test_equation_depends_on_its_symbols() -> None:
    dr = _valid_dr()
    if not dr["module_b"]["equations"] or not dr["module_b"]["equations"][0].get("variables"):
        return
    var = dr["module_b"]["equations"][0]["variables"][0]
    idx = next(i for i, s in enumerate(dr["module_b"]["symbols"]) if s["symbol"] == var)
    records, _ = evaluate_items(dr, [_issue(f"module_b.symbols[{idx}].evidence[0]", "quote_not_verbatim")])
    assert _by_ref(records)["module_b.equations[0]"].deps_ok is False
    assert _by_ref(records)["module_b.equations[0]"].accepted(require_audit=False) is False


def test_grade_thresholds_and_critical_omissions() -> None:
    assert grade({"B": 0.6, "C": 0.7, "D": 0.7}) == "usable"
    assert grade({"B": 0.6, "C": 0.7, "D": 0.7}, critical_omissions=1) == "partial"
    assert grade({"B": 0.2, "C": 0.4, "D": 0.1}) == "partial"
    assert grade({"B": 0.1, "C": 0.1, "D": 0.1}) == "unusable"


def test_coverage_is_per_module_and_deterministic() -> None:
    dr = _valid_dr()
    r1, _ = evaluate_items(dr, [])
    r2, _ = evaluate_items(deepcopy(dr), [])
    assert coverage(r1, require_audit=False) == coverage(r2, require_audit=False)
    assert all(v == 1.0 for v in coverage(r1, require_audit=False).values())


def test_resolve_returns_none_for_non_items() -> None:
    items = {"module_e.claims[0]": {"claim_key": "C-1"}}
    assert (
        resolve_audit_ref("equation_audit eq (9)", items, {"module_e.claims": ["module_e.claims[0]"]}) is None
    )


def test_item_keys_are_stable_unique_and_order_independent() -> None:
    from metron_csk.distill.items import derive_item_keys

    dr = _valid_dr()
    keys = derive_item_keys(dr)
    assert len(set(keys.values())) == len(keys)
    claim_key = dr["module_e"]["claims"][0]["claim_key"]
    assert keys["module_e.claims[0]"] == f"E.claims:{claim_key}"
    assert keys["module_b.symbols[0]"] == "B.symbols:M"

    # Adding an unrelated claim in front must not change existing natural keys.
    dr2 = deepcopy(dr)
    extra = deepcopy(dr2["module_e"]["claims"][0])
    extra["claim_key"] = "C-099"
    dr2["module_e"]["claims"].insert(0, extra)
    assert derive_item_keys(dr2)["module_e.claims[1]"] == f"E.claims:{claim_key}"

    # Duplicate identical content never collides.
    dr3 = deepcopy(dr)
    dr3["module_e"]["claims"].append(deepcopy(dr3["module_e"]["claims"][0]))
    ks = list(derive_item_keys(dr3).values())
    assert len(set(ks)) == len(ks)
