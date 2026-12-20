"""Per-item aggregation of Gate 1 / Gate 2 outcomes (design: docs/design/DISENO_PUERTA_POR_ITEM.md, F0).

Pure and deterministic: no network, no model calls, no clock. Given a distillation record (DR), its
Gate 1 issues and the audit verdicts, it classifies every evidence-bearing item and derives per-module
coverage and a provisional document grade. It does not change what the pipeline publishes.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from metron_csk.distill.gates import Gate1Issue, _iter_evidence_items

# Item-level blocking codes. ``symbol_undefined`` is non-blocking for the document gate today but
# means an unmet dependency for the equation that uses the symbol.
ITEM_BLOCKING_CODES = frozenset(
    {
        "schema_error",
        "invalid_page",
        "quote_not_verbatim",
        "unverified_number",
        "locator_mismatch",
        "latex_invalid",
        "first_person_prohibited",
        "local_path_prohibited",
        "platform_leak_prohibited",
        "symbol_undefined",
    }
)
_AUTO_REJECT = frozenset({"unsupported", "wrong_value", "wrong_unit", "wrong_locator", "quote_not_verbatim"})
# Accepted, but verified less strictly than a literal on-page quote (kept visible in the record).
WEAK_VERIFICATION_CODES = frozenset({"page_adjusted", "table_numeric_match", "equation_locator_match"})
_G2_RANK = {"unaudited": 0, "supported": 1, "discrepancy": 2, "rejected": 3}
_LABEL_FIELDS = (
    "claim_key",
    "symbol",
    "id",
    "term",
    "name",
    "label",
    "key",
    "parameter",
    "statement",
    "text",
)
_BARE_REF_RE = re.compile(r"^(?P<group>module_[a-e][\w.]*?)\s+(?P<label>\S.*)$", re.S)
_REF_RE = re.compile(r"^(?P<group>module_[a-e][\w.]*?)\[(?P<token>[^\]]*)\](?P<rest>.*)$", re.S)

# Provisional thresholds of the design (section 3.4); calibrated with F0 data.
USABLE_MIN = {"B": 0.50, "C": 0.60, "D": 0.60}
PARTIAL_MIN = 0.30


_NATURAL_KEY_FIELDS = ("claim_key", "symbol", "id", "term", "name", "label", "parameter")


def _content_hash(item: Mapping[str, Any]) -> str:
    payload = json.dumps(item, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:8]


def derive_item_keys(dr: Mapping[str, Any]) -> dict[str, str]:
    """Map positional item refs to stable ``item_key`` values (deterministic, not model-generated).

    ``<module>.<group>:<natural key>`` when the record gives one (``claim_key``, ``symbol``, equation
    ``id`` ...), else ``<module>.<group>:#<sha8 of the item>``. Duplicates get the content hash appended,
    so a key never changes when unrelated items are added, removed or reordered.
    """
    raw = _iter_evidence_items(dr)
    keys: dict[str, str] = {}
    seen: set[str] = set()
    for mod, ref, item in raw:
        group = re.sub(r"\[\d+\]$", "", ref).removeprefix(f"module_{mod.lower()}.")
        natural = next((str(item[f]).strip() for f in _NATURAL_KEY_FIELDS if item.get(f)), "")
        base = f"{mod}.{group}:{natural}" if natural else f"{mod}.{group}:#{_content_hash(item)}"
        key = base if base not in seen else f"{base}#{_content_hash(item)}"
        n = 2
        while key in seen:  # identical duplicate content
            key = f"{base}#{_content_hash(item)}-{n}"
            n += 1
        seen.add(key)
        keys[ref] = key
    return keys


@dataclass(slots=True)
class ItemRecord:
    item_ref: str
    module: str
    item_key: str
    g1: str  # pass | adjusted | fail
    g1_codes: list[str] = field(default_factory=list)
    g2: str = "unaudited"  # supported | discrepancy | rejected | unaudited
    deps_ok: bool = True

    def accepted(self, *, require_audit: bool) -> bool:
        if self.g1 == "fail" or not self.deps_ok:
            return False
        if self.g2 == "rejected" or self.g2 == "discrepancy":
            return False
        return self.g2 == "supported" or not require_audit

    def to_json(self) -> dict[str, Any]:
        return {
            "item_key": self.item_key,
            "item_ref": self.item_ref,
            "module": self.module,
            "g1": self.g1,
            "g1_codes": self.g1_codes,
            "g2": self.g2,
            "deps_ok": self.deps_ok,
        }


def _owning_item(issue_ref: str, item_refs: Sequence[str]) -> str | None:
    for it in item_refs:  # item_refs sorted by length descending
        if issue_ref == it or issue_ref.startswith(it + ".") or issue_ref.startswith(it + "["):
            return it
    return None


def _labels(item: Mapping[str, Any]) -> list[str]:
    out: list[str] = []
    for f in _LABEL_FIELDS:
        v = item.get(f)
        if isinstance(v, str) and v:
            out.append(v.strip())
    return out


def resolve_audit_ref(
    audit_ref: str, items: Mapping[str, Mapping[str, Any]], by_group: Mapping[str, list[str]]
) -> str | None:
    """Map a free-form auditor ref (index, key or text label) to a canonical item ref."""
    ref = audit_ref.strip()
    for it in sorted(items, key=len, reverse=True):
        if ref == it or ref.startswith(it + "."):
            return it
    m = _REF_RE.match(ref)
    if m:
        group, token, rest = m.group("group"), m.group("token"), m.group("rest").strip()
    else:
        m2 = _BARE_REF_RE.match(ref)  # "module_b.symbols f(k)": group, space, label
        if not m2:
            return None
        group, token, rest = m2.group("group"), m2.group("label").strip(), ""
    candidates = by_group.get(group, [])
    if token.isdigit():
        wanted = f"{group}[{int(token)}]"
        return wanted if wanted in items else None
    tok = token.strip().casefold()
    full = (token + " " + rest).strip().casefold()
    for it in candidates:
        for lab in _labels(items[it]):
            low = lab.casefold()
            if low == tok or low.startswith(tok) or tok.startswith(low) or low.startswith(full[:40]):
                return it
    return None


def evaluate_items(
    dr: Mapping[str, Any],
    gate1_issues: Iterable[Gate1Issue],
    *,
    audit_verdicts: Sequence[Mapping[str, Any]] = (),
    gate2_kept: Iterable[str] = (),
    gate2_discarded: Iterable[str] = (),
    gate2_disputed: Iterable[str] = (),
    keyed_verdicts: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[list[ItemRecord], dict[str, int]]:
    """Return per-item records and counters (audit refs resolved / unresolved)."""
    raw = _iter_evidence_items(dr)
    items: dict[str, Mapping[str, Any]] = {ref: it for _, ref, it in raw}
    module_of = {ref: mod for mod, ref, _ in raw}
    by_group: dict[str, list[str]] = {}
    for ref in items:
        by_group.setdefault(re.sub(r"\[\d+\]$", "", ref), []).append(ref)
    order = sorted(items, key=len, reverse=True)

    item_keys = derive_item_keys(dr)
    records = {ref: ItemRecord(ref, module_of[ref], item_keys[ref], "pass") for ref in items}
    for iss in gate1_issues:
        owner = _owning_item(iss.item_ref, order)
        if owner is None:
            continue
        rec = records[owner]
        if iss.code in ITEM_BLOCKING_CODES:
            rec.g1 = "fail"
            rec.g1_codes.append(iss.code)
        elif iss.code in WEAK_VERIFICATION_CODES and rec.g1 == "pass":
            rec.g1 = "adjusted"
            rec.g1_codes.append(iss.code)

    # Gate 2: status from the reconciled lists first, raw verdict otherwise.
    kept, disc, disp = set(gate2_kept), set(gate2_discarded), set(gate2_disputed)
    resolved = unresolved = 0
    for v in audit_verdicts:
        aref = str(v["item_ref"])
        target = resolve_audit_ref(aref, items, by_group)
        if target is None:
            unresolved += 1
            continue
        resolved += 1
        verdict = str(v["verdict"])
        if aref in disc or verdict in _AUTO_REJECT:
            status = "rejected"
        elif aref in disp:
            status = "discrepancy"
        elif aref in kept or verdict == "supported":
            status = "supported"
        else:
            status = "discrepancy"
        # The worst verdict wins when several audit rows map to one item.
        if _G2_RANK[status] > _G2_RANK[records[target].g2]:
            records[target].g2 = status

    if keyed_verdicts is not None:
        # F2 path: one verdict per item_key replaces the free-form legacy references entirely.
        for rec in records.values():
            keyed = keyed_verdicts.get(rec.item_key)
            if keyed is None:
                rec.g2 = "unaudited"
            elif keyed["verdict"] == "supported":
                rec.g2 = "supported"
            elif keyed["verdict"] in _AUTO_REJECT:
                rec.g2 = "rejected"
            else:
                rec.g2 = "discrepancy"
        resolved = sum(1 for r in records.values() if r.g2 != "unaudited")
        unresolved = 0

    _apply_equation_dependencies(dr, records)
    return [records[r] for r in items], {"audit_resolved": resolved, "audit_unresolved": unresolved}


def _apply_equation_dependencies(dr: Mapping[str, Any], records: dict[str, ItemRecord]) -> None:
    """An equation depends on the symbols it declares as variables."""
    module_b = dr.get("module_b", {})
    symbols = {
        str(s.get("symbol")): f"module_b.symbols[{i}]" for i, s in enumerate(module_b.get("symbols", []))
    }
    for i, eq in enumerate(module_b.get("equations", [])):
        eref = f"module_b.equations[{i}]"
        if eref not in records:
            continue
        for var in eq.get("variables", []):
            sref = symbols.get(str(var))
            if (
                sref is None
                or sref not in records
                or records[sref].g1 == "fail"
                or records[sref].g2
                in (
                    "rejected",
                    "discrepancy",
                )
            ):
                records[eref].deps_ok = False
                break


def coverage(records: Sequence[ItemRecord], *, require_audit: bool) -> dict[str, float]:
    out: dict[str, float] = {}
    for mod in "ABCDE":
        sel = [r for r in records if r.module == mod]
        if sel:
            out[mod] = sum(r.accepted(require_audit=require_audit) for r in sel) / len(sel)
    return out


def grade(cov: Mapping[str, float], *, critical_omissions: int = 0) -> str:
    """Provisional document grade (design section 3.4)."""
    if cov and all(cov.get(m, 1.0) >= t for m, t in USABLE_MIN.items()) and critical_omissions == 0:
        return "usable"
    if any(v >= PARTIAL_MIN for v in cov.values()):
        return "partial"
    return "unusable"
