"""Deterministic rendering of validated DR to L4 Markdown, CLM rows, and glossary (design §18.7)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import yaml

REQUIRED_L4_ANCHORS: tuple[str, ...] = (
    "problem_and_scope",
    "metrological_setup",
    "terms_and_symbols",
    "mathematical_formulation",
    "procedures_described",
    "parameters_and_thresholds",
    "normative_requirements",
    "reported_results",
    "assumptions_and_invariants",
    "limitations_and_failure_modes",
    "atomic_claims",
    "platform_relevance",
)


def _fmt_ev(ev_list: list[Mapping[str, Any]]) -> str:
    if not ev_list:
        return ""
    first = ev_list[0]
    return f"(p. {first['page_printed']}, {first['locator']}: \"{first['quote']}\")"


def render_l4_markdown(
    dr: Mapping[str, Any],
    *,
    upstream_origin: Mapping[str, Any],
    source_citation: str = "",
) -> str:
    """Deterministically render a Distillation Record into canonical English L4 Markdown."""
    src_id = str(dr["source_id"])
    mod_a = dr["module_a"]
    mod_b = dr["module_b"]
    mod_c = dr["module_c"]
    mod_d = dr["module_d"]
    mod_e = dr["module_e"]
    mod_f = dr.get("module_f")

    frontmatter = {
        "document_id": f"DOC-{src_id}",
        "source_id": src_id,
        "layer": "L4",
        "doc_type": "literature_distillation",
        "canonical_lang": "en",
        "verification_level": "pending_visual_check",
        "status": "draft",
        "product_modules": list(upstream_origin.get("product_modules", [])),
        "kaas_exposure": str(upstream_origin.get("kaas_exposure", "bounded")),
        "ip_clearance": str(upstream_origin.get("ip_clearance", "third_party_quotes_bounded")),
        "upstream_origin": dict(upstream_origin),
    }

    lines: list[str] = [
        "---",
        yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=False).strip(),
        "---",
        "",
        f"# Literature Distillation — {src_id}",
        "",
    ]
    if source_citation:
        lines.extend([f"> Primary source: {source_citation}", ""])

    # 1. Problem and Scope
    lines.extend(["## 1. Problem and Scope {#problem_and_scope}", ""])
    lines.append(f"- **Document kind:** `{mod_a['document_kind']}`")
    lines.append(f"- **Problem:** {mod_a['problem']['statement']} {_fmt_ev(mod_a['problem']['evidence'])}")
    if mod_a.get("hypothesis"):
        lines.append(
            f"- **Hypothesis:** {mod_a['hypothesis']['statement']} {_fmt_ev(mod_a['hypothesis']['evidence'])}"
        )
    if mod_a.get("scope_in"):
        lines.append("- **In scope:** " + "; ".join(str(x) for x in mod_a["scope_in"]))
    if mod_a.get("scope_out"):
        lines.append("- **Out of scope:** " + "; ".join(str(x) for x in mod_a["scope_out"]))
    lines.append("")

    # 2. Metrological Setup
    lines.extend(["## 2. Metrological Setup {#metrological_setup}", ""])
    setup = mod_a["setup"]
    has_setup = False
    for group in ("devices", "targets", "illumination", "measurement", "datasets", "software"):
        for item in setup.get(group, []):
            has_setup = True
            lines.append(f"- **{group} — {item['name']}:** {item['details']} {_fmt_ev(item['evidence'])}")
    if not has_setup:
        lines.append("No experimental setup items reported by the source.")
    lines.append("")

    # 3. Terms and Symbols
    lines.extend(["## 3. Terms and Symbols {#terms_and_symbols}", ""])
    for term in mod_b.get("terms", []):
        lines.append(f"- **{term['term']}:** \"{term['definition_quote']}\" {_fmt_ev(term['evidence'])}")
    for sym in mod_b.get("symbols", []):
        unit_str = f" [{sym['unit']}]" if sym.get("unit") else ""
        conv_str = f" ({sym['convention']})" if sym.get("convention") else ""
        lines.append(f"- `{sym['symbol']}`{unit_str}{conv_str}: {sym['meaning']} {_fmt_ev(sym['evidence'])}")
    if not mod_b.get("terms") and not mod_b.get("symbols"):
        lines.append("No explicit terms or symbols extracted.")
    lines.append("")

    # 4. Mathematical Formulation
    lines.extend(["## 4. Mathematical Formulation {#mathematical_formulation}", ""])
    for eq in mod_b.get("equations", []):
        lines.append(f"### Equation {eq['id']} ({eq['role']}, `{eq['transcription']}`)")
        lines.append("")
        lines.append(f"$$\n{eq['latex']}\n$$")
        lines.append("")
        if eq.get("convention"):
            lines.append(f"- **Convention:** {eq['convention']}")
        lines.append(f"- **Evidence:** {_fmt_ev(eq['evidence'])}")
        lines.append("")
    if not mod_b.get("equations"):
        lines.append("No formal equations extracted.")
        lines.append("")

    # 5. Procedures Described
    lines.extend(["## 5. Procedures Described {#procedures_described}", ""])
    for proc in mod_c.get("procedures", []):
        lines.append(f"### {proc['procedure_id']}: {proc['name']}")
        lines.append(f"Purpose: {proc['purpose']} {_fmt_ev(proc['evidence'])}")
        for step in sorted(proc["steps"], key=lambda s: int(s["order"])):
            lines.append(f"1. **Step {step['order']}:** {step['action']} {_fmt_ev(step['evidence'])}")
        lines.append("")
    if not mod_c.get("procedures"):
        lines.append("No step-by-step author procedures extracted.")
        lines.append("")

    # 6. Parameters and Thresholds
    lines.extend(["## 6. Parameters and Thresholds {#parameters_and_thresholds}", ""])
    for par in mod_c.get("parameters", []):
        unit_s = f" {par['unit']}" if par.get("unit") else ""
        lines.append(f"- `{par['name']}` ({par['kind']}): {par['value']}{unit_s} {_fmt_ev(par['evidence'])}")
    for ac in mod_c.get("acceptance_criteria", []):
        unit_s = f" {ac['unit']}" if ac.get("unit") else ""
        lines.append(
            f"- **Criterion:** `{ac['metric']} {ac['comparator']} {ac['threshold']}{unit_s}` "
            f"{_fmt_ev(ac['evidence'])}"
        )
    if not mod_c.get("parameters") and not mod_c.get("acceptance_criteria"):
        lines.append("No explicit numerical parameters or acceptance thresholds extracted.")
    lines.append("")

    # 7. Normative Requirements
    lines.extend(["## 7. Normative Requirements {#normative_requirements}", ""])
    for req in mod_c.get("normative_requirements", []):
        lines.append(
            f"- **{req['req_id']} (`{req['modality']}`):** \"{req['text_quote']}\" {_fmt_ev(req['evidence'])}"
        )
    if not mod_c.get("normative_requirements"):
        lines.append("No normative requirements extracted.")
    lines.append("")

    # 8. Reported Results
    lines.extend(["## 8. Reported Results {#reported_results}", ""])
    for res in mod_d.get("results", []):
        unit_s = f" {res['unit']}" if res.get("unit") else ""
        lines.append(
            f"- `{res['metric']}` = {res['value']}{unit_s} "
            f"[protocol: `{res['evaluation_protocol']}`] {_fmt_ev(res['evidence'])}"
        )
    for cmp_item in mod_d.get("comparisons", []):
        lines.append(
            f"- **Comparison ({cmp_item['method_a']} vs {cmp_item['method_b']} on {cmp_item['metric']}):** "
            f"{cmp_item['outcome']} {_fmt_ev(cmp_item['evidence'])}"
        )
    for inc in mod_d.get("internal_inconsistencies", []):
        lines.append(
            f"- **Internal inconsistency:** {inc['description']} "
            f"{_fmt_ev([inc['evidence_a']])} vs {_fmt_ev([inc['evidence_b']])}"
        )
    if not mod_d.get("results") and not mod_d.get("comparisons"):
        lines.append("No quantitative benchmark results extracted.")
    lines.append("")

    # 9. Assumptions and Invariants
    lines.extend(["## 9. Assumptions and Invariants {#assumptions_and_invariants}", ""])
    for asm in mod_e.get("assumptions", []):
        lines.append(f"- **Assumption ({asm['kind']}):** {asm['statement']} {_fmt_ev(asm['evidence'])}")
    for inv in mod_e.get("invariances", []):
        lines.append(f"- **Invariance ({inv['property']}):** {inv['behavior']} {_fmt_ev(inv['evidence'])}")
    if not mod_e.get("assumptions") and not mod_e.get("invariances"):
        lines.append("No explicit assumptions or invariances extracted.")
    lines.append("")

    # 10. Limitations and Failure Modes
    lines.extend(["## 10. Limitations and Failure Modes {#limitations_and_failure_modes}", ""])
    for lim in mod_e.get("limitations", []):
        lines.append(
            f"- **When {lim['condition']}:** {lim['effect']} (`{lim['origin']}`) {_fmt_ev(lim['evidence'])}"
        )
    if not mod_e.get("limitations"):
        lines.append("No explicit limitations declared by the authors.")
    lines.append("")

    # 11. Atomic Claims
    lines.extend(
        [
            "## 11. Atomic Claims {#atomic_claims}",
            "",
            "| Claim Key | Type | Statement | Origin | Locator | Verification |",
            "|---|---|---|---|---|---|",
        ]
    )
    for clm in mod_e.get("claims", []):
        ev = clm["evidence"][0]
        loc = f"p. {ev['page_printed']}, {ev['locator']}"
        stmt = str(clm["statement"]).replace("|", "\\|")
        lines.append(
            f"| {clm['claim_key']} | {clm['claim_type']} | {stmt} | {clm['origin']} "
            f"| {loc} | pending_visual_check |"
        )
    lines.append("")

    # 12. Platform Relevance (Module F, delimited)
    lines.extend(["## 12. Platform Relevance {#platform_relevance}", ""])
    if isinstance(mod_f, Mapping):
        lines.append(str(mod_f.get("operational_summary", "")))
        lines.append("")
        for lnk in mod_f.get("links", []):
            lines.append(
                f"- `{lnk['claim_key']}` -> `{lnk['target_id']}` (`{lnk['relation']}`): {lnk['rationale']}"
            )
    else:
        lines.append("Synthesis module F not yet generated.")
    lines.append("")

    return "\n".join(lines)


def render_claim_rows(
    dr: Mapping[str, Any],
    *,
    starting_claim_num: int = 1,
    chunk_id_prefix: str | None = None,
) -> list[dict[str, Any]]:
    """Render Module E claims into csk_core.claims rows (verification_level=pending_visual_check)."""
    kind_map = {
        "threshold": "threshold",
        "convention": "convention",
        "precondition": "precondition",
        "limitation": "limitation",
        "definition": "definition",
        "procedure_hint": "procedure_hint",
        "empirical_result": "threshold",
        "recommendation": "procedure_hint",
        "mathematical_property": "convention",
    }
    rows: list[dict[str, Any]] = []
    num = starting_claim_num
    doc_chunk = chunk_id_prefix or f"CHK-{dr['source_id']}-atomic_claims-en"

    for clm in dr["module_e"]["claims"]:
        ev = clm["evidence"][0]
        rows.append(
            {
                "claim_id": f"CLM-{num:06d}",
                "local_claim_key": str(clm["claim_key"]),
                "chunk_id": doc_chunk,
                "claim_kind": kind_map[str(clm["claim_type"])],
                "canonical_lang": "en",
                "statement": str(clm["statement"]),
                "formal": {
                    "conditions": list(clm.get("conditions", [])),
                    "payload": dict(clm.get("payload", {})),
                    "predicate_sketch": clm.get("predicate_sketch"),
                },
                "locator": f"p. {ev['page_printed']}, {ev['locator']}",
                "verification_level": "pending_visual_check",
            }
        )
        num += 1
    return rows


def render_glossary_candidates(dr: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Extract glossary term candidates from Module B terms and symbols."""
    candidates: list[dict[str, Any]] = []
    for term in dr["module_b"].get("terms", []):
        t = str(term["term"])
        candidates.append(
            {
                "term_id": t.lower().replace(" ", "_"),
                "entity_id": None,
                "lang": "en",
                "term": t,
                "kind": "preferred",
                "definition": str(term["definition_quote"]),
            }
        )
    for sym in dr["module_b"].get("symbols", []):
        s = str(sym["symbol"])
        candidates.append(
            {
                "term_id": f"sym_{s.lower()}",
                "entity_id": None,
                "lang": "en",
                "term": s,
                "kind": "abbreviation",
                "definition": str(sym["meaning"]),
            }
        )
    return candidates
