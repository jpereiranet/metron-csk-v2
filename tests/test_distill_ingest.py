"""K4 ingestion: global claim ids, chunking by anchors, no promotion (audit C4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from metron_csk.distill.ingest import (
    DISTILLED_CLAIM_ID_START,
    ClaimIdRegistry,
    build_k4_bundle,
    split_sections,
)
from metron_csk.store.validator import validate_release_bundle

ROOT = Path(__file__).resolve().parents[1]
BASE = json.loads((ROOT / "knowledge/releases/m5_reference_case.json").read_text(encoding="utf-8"))


def _write_source(root: Path, sid: str, statements: list[str], *, gate1: bool = False) -> None:
    d = root / sid
    d.mkdir(parents=True)
    md = (
        f"---\ndocument_id: DOC-{sid}\nsource_id: {sid}\nlayer: L4\n"
        "doc_type: literature_distillation\nproduct_modules:\n- core_science\n---\n\n"
        f"# Literature Distillation - {sid}\n\n"
        "## 1. Problem and Scope {#problem_and_scope}\n\nSome problem.\n\n"
        "## 11. Atomic Claims {#atomic_claims}\n\n- claims here\n"
    )
    (d / f"DOC-{sid}.md").write_text(md, encoding="utf-8")
    claims = [
        {
            "claim_id": "CLM-000001",  # per-source numbering, as emitted by the distiller
            "local_claim_key": f"C-{i:03d}",
            "chunk_id": f"CHK-{sid}-atomic_claims-en",
            "claim_kind": "definition",
            "canonical_lang": "en",
            "statement": text,
            "formal": None,
            "locator": "p. 1, Abstract",
            "verification_level": "pending_visual_check",
        }
        for i, text in enumerate(statements, start=1)
    ]
    (d / "claims.json").write_text(json.dumps(claims), encoding="utf-8")
    (d / "summary.json").write_text(
        json.dumps({"gate0_passed": True, "gate1_passed": gate1, "gate1_issues": ["x"] * (not gate1)}),
        encoding="utf-8",
    )


def test_split_sections_extracts_anchored_sections() -> None:
    body = "pre\n## 1. A {#a_b}\nx\n## 2. B {#b}\ny\n"
    assert split_sections(body) == [("a_b", "1. A", "x"), ("b", "2. B", "y")]


def test_claim_ids_are_global_unique_stable_and_above_reserved_range(tmp_path: Path) -> None:
    _write_source(tmp_path, "SRC-000001", ["A is B.", "C is D."])
    _write_source(tmp_path, "SRC-000002", ["E is F."])  # same local keys/ids as source 1
    reg = ClaimIdRegistry()
    bundle, rep = build_k4_bundle(BASE, tmp_path, reg, release_id="r-k4", claim_policy="all")
    base_ids = {x["claim_id"] for x in BASE["claims"]}
    new = [c["claim_id"] for c in bundle["claims"] if c["claim_id"] not in base_ids]
    assert len(new) == 3 == len(set(new))
    assert min(int(i.split("-")[1]) for i in new) >= DISTILLED_CLAIM_ID_START
    assert rep.documents == 2 and rep.claims == 3

    # Re-running with the persisted registry reproduces identical ids (idempotent).
    reg2 = ClaimIdRegistry(json.loads(reg.to_json())["ids"])
    bundle2, _ = build_k4_bundle(BASE, tmp_path, reg2, release_id="r-k4", claim_policy="all")
    assert bundle2 == bundle


def test_changed_statement_gets_new_id_and_old_id_is_never_reused(tmp_path: Path) -> None:
    _write_source(tmp_path, "SRC-000001", ["A is B."])
    reg = ClaimIdRegistry()
    b1, _ = build_k4_bundle(BASE, tmp_path, reg, release_id="r1", claim_policy="all")
    old = b1["claims"][-1]["claim_id"]
    (tmp_path / "SRC-000001" / "claims.json").unlink()
    claims = [{"local_claim_key": "C-001", "chunk_id": None, "claim_kind": "definition",
               "statement": "A is not B.", "locator": "p. 2"}]
    (tmp_path / "SRC-000001" / "claims.json").write_text(json.dumps(claims), encoding="utf-8")
    b2, _ = build_k4_bundle(BASE, tmp_path, reg, release_id="r2", claim_policy="all")
    assert b2["claims"][-1]["claim_id"] != old


def test_everything_is_draft_pending_and_never_production(tmp_path: Path) -> None:
    _write_source(tmp_path, "SRC-000001", ["A is B."])
    bundle, rep = build_k4_bundle(BASE, tmp_path, ClaimIdRegistry(), release_id="r-k4", claim_policy="all")
    doc = bundle["documents"][-1]
    assert doc["status"] == "draft" and doc["visibility"] == "licensed"
    assert doc["frontmatter"]["distillation_gates"]["gate1_passed"] is False
    assert rep.gate1_failed_sources == 1
    assert all(c["verification_level"] == "pending_visual_check" for c in bundle["claims"][-1:])
    assert validate_release_bundle(bundle, schemas_dir=ROOT / "schemas") == []
    with pytest.raises(ValueError, match="production"):
        build_k4_bundle(
            BASE, tmp_path, ClaimIdRegistry(), release_id="r", channel="production", claim_policy="all"
        )


def test_only_gate1_passed_skips_failing_sources(tmp_path: Path) -> None:
    _write_source(tmp_path, "SRC-000001", ["A is B."], gate1=False)
    _write_source(tmp_path, "SRC-000002", ["C is D."], gate1=True)
    _, rep = build_k4_bundle(
        BASE, tmp_path, ClaimIdRegistry(), release_id="r", only_gate1_passed=True, claim_policy="all"
    )
    assert rep.sources_ingested == ["SRC-000002"]
    assert rep.sources_skipped == {"SRC-000001": "gate1_failed"}


def test_committed_registry_is_consistent() -> None:
    path = ROOT / "knowledge/registries/claim_ids.json"
    if not path.exists():
        pytest.skip("registry not generated yet")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    ids = list(data["ids"].values())
    assert len(ids) == len(set(ids))
    assert all(int(i.split("-")[1]) >= DISTILLED_CLAIM_ID_START for i in ids)
    assert data["next_id"] > max(int(i.split("-")[1]) for i in ids)


def test_audited_policy_keeps_only_claims_supported_by_gate2(tmp_path: Path) -> None:
    _write_source(tmp_path, "SRC-000001", ["A is B.", "C is D.", "E is F.", "G is H."])
    d = tmp_path / "SRC-000001"
    summary = json.loads((d / "summary.json").read_text(encoding="utf-8"))
    summary["gate2_summary"] = {
        "kept_refs": ["module_e.claims[C-001]"],
        "discarded_refs": ["module_e.claims[C-002]"],
        "disputed_refs": ["module_e.claims[C-003]"],
    }
    (d / "summary.json").write_text(json.dumps(summary), encoding="utf-8")  # C-004: unaudited
    bundle, rep = build_k4_bundle(BASE, tmp_path, ClaimIdRegistry(), release_id="r")
    new = [c for c in bundle["claims"] if c["statement"] in {"A is B.", "C is D.", "E is F.", "G is H."}]
    assert [c["statement"] for c in new] == ["A is B."]
    assert rep.claims_excluded == {"discarded": 1, "disputed": 1, "unaudited": 1}
