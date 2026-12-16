"""Deterministic Gate 1 and Gate 2 verification for Distillation Records (design §18.6)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import cache
from typing import TYPE_CHECKING, Any

import jsonschema

from metron_csk.distill.prepare import PreparedDocument
from metron_csk.distill.schemas import load_audit_schema, load_dr_schema

if TYPE_CHECKING:
    import pint

_LIGATURES = {
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb00": "ff",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
    "\u201c": '"',
    "\u201d": '"',
    "\u2018": "'",
    "\u2019": "'",
}

_FIRST_PERSON_RE = re.compile(r"\b(?:we|our|ours|us|i|my)\b", re.IGNORECASE)
_LOCAL_PATH_RE = re.compile(r"(?:[A-Za-z]:\\|/Users/|/home/|\.pdf\b|\.md\b)", re.IGNORECASE)
_PLATFORM_REF_RE = re.compile(r"\b(?:CAP|OPR|PRT|RUL|MTH|GOL)-\d{6}\b|\bmetron\b", re.IGNORECASE)
_NUMERIC_RE = re.compile(r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?")

_CUSTOM_UNITS: frozenset[str] = frozenset(
    {
        # Colorimetry & densitometry
        "de",
        "de unit",
        "de units",
        "de00",
        "ciede2000",
        "de94",
        "de76",
        "de*ab",
        "deab",
        "deltae",
        "delta_e",
        "delta e",
        "delta-e",
        "delta e*ab",
        "delta e00",
        "δe",
        "∆e",
        "δe00",
        "δe94",
        "δe76",
        "δe*",
        "δe*ab",
        "δeab",
        "δe_ab",
        "δe_00",
        "δc",
        "δc*",
        "δh",
        "δl",
        "δl*",
        "cmc",
        "cmc(1:1)",
        "cmc(1:1) de",
        "cmc(1:1) de unit",
        "cmc(2:1)",
        "l*",
        "a*",
        "b*",
        "c*",
        "h*",
        "l*a*b*",
        "cie l*a*b*",
        "cielab",
        "xyz",
        "srgb",
        "rgb",
        "od",
        "density",
        "optical density",
        "mired",
        "cct",
        "cri",
        "tlci",
        "ssi",
        "kelvin",
        # Optics, resolution, MTF/SFR (ISO 12233, ISO 19264, Metamorfoze)
        "px",
        "pixel",
        "pixels",
        "of pixels",
        "lp/mm",
        "cy/mm",
        "cycles/mm",
        "cy/px",
        "cycles/px",
        "cycles/pixel",
        "lp/ph",
        "lw/ph",
        "mtf",
        "mtf50",
        "sfr",
        "sfr50",
        "sfr10",
        "nyquist",
        "f-stop",
        "f-stops",
        "ev",
        "stop",
        "stops",
        "diopter",
        "diopters",
        "um",
        "µm",
        "deg",
        "degree",
        "degrees",
        "°",
        "◦",
        "wavelength fraction",
        "arcmin",
        "arcsec",
        "mrad",
        # Noise, dynamic range & RAW sensor (EMVA 1288, ISO 15739)
        "bit",
        "bits",
        "bpp",
        "bpc",
        "bits/pixel",
        "bits/channel",
        "adu",
        "dn",
        "e-",
        "electrons",
        "e-/adu",
        "adu/e-",
        "e-/dn",
        "dn/e-",
        "photons",
        "photons/px",
        "db",
        "snr",
        "cnr",
        "dr",
        "dynamic range",
        "iso",
        "ei",
        "ire",
        "oecf",
        "prnu",
        "dsnu",
        "fpn",
        # Radiometry, photometry & polarization
        "nm",
        "k",
        "sr",
        "cd/m2",
        "cd/m^2",
        "w/sr/m2",
        "w/m2/sr/nm",
        "lux",
        "lx",
        "lm/w",
        "dolp",
        "aolp",
        "stokes",
        # Dimensionless, statistics & experimental counts
        "%",
        "percent",
        "ratio",
        "unitless",
        "dimensionless",
        "normalized",
        "arbitrary",
        "arb. units",
        "a.u.",
        "au",
        "none",
        "n/a",
        "rmse",
        "mae",
        "rms",
        "std",
        "sd",
        "cv",
        "r2",
        "r^2",
        "count",
        "sample",
        "samples",
        "measurement",
        "measurements",
        "patch",
        "patches",
        "step",
        "steps",
        "level",
        "levels",
        "gray levels",
        "channel",
        "channels",
        "image",
        "images",
        "frame",
        "frames",
        "capture",
        "captures",
        "trial",
        "trials",
        "iteration",
        "iterations",
        "coefficient",
        "coefficients",
        "term",
        "terms",
        "order",
        "orders",
    }
)


@cache
def _unit_registry() -> pint.UnitRegistry[Any]:
    # Imported on first use: pint belongs to the ``distill`` extra, and publishing does not need it.
    import pint

    ureg: pint.UnitRegistry[Any] = pint.UnitRegistry()
    return ureg


def normalize_quote_text(text: str) -> str:
    """Normalize NFKC, ligatures, punctuation, hyphenated linebreaks, and whitespace."""
    norm = unicodedata.normalize("NFKC", text)
    for src, dst in _LIGATURES.items():
        norm = norm.replace(src, dst)
    norm = re.sub(r"-\s*\n\s*", "", norm)
    norm = re.sub(r"\s+", " ", norm).strip().casefold()
    return norm


_MIN_SQUASH_CHARS = 20
_SQUASH_RE = re.compile(r"[\s\-\u00ad\u2010\u2011]+")


def squash_for_match(normalized: str) -> str:
    """Remove whitespace and hyphen-like characters from already normalized text."""
    return _SQUASH_RE.sub("", normalized)


def verify_quote_on_page(quote: str, page_text: str, *, min_similarity: float = 0.97) -> tuple[bool, float]:
    """Verify a <=30-word verbatim quote appears on page_text with similarity >= min_similarity."""
    words = quote.strip().split()
    if not words or len(words) > 30:
        return False, 0.0
    nq = normalize_quote_text(quote)
    np_txt = normalize_quote_text(page_text)
    if len(nq) < 5 or not np_txt:
        return False, 0.0
    if nq in np_txt:
        return True, 1.0
    # PDF extraction drops hyphens at line breaks ("rg-chromaticity" -> "rgchromaticity") and may
    # glue or split words; compare again ignoring whitespace and hyphens (ADR 0005).
    sq = squash_for_match(nq)
    if len(sq) >= _MIN_SQUASH_CHARS and sq in squash_for_match(np_txt):
        return True, 1.0

    # Sliding window character similarity for minor OCR / spacing differences
    q_len = len(nq)
    best = 0.0
    step = max(1, q_len // 6)
    for start in range(0, max(1, len(np_txt) - q_len + 1), step):
        window = np_txt[start : start + q_len + 12]
        ratio = SequenceMatcher(None, nq, window).ratio()
        if ratio > best:
            best = ratio
            if best >= min_similarity:
                return True, best
    return False, best


def is_valid_unit(unit: str | None) -> bool:
    """Validate unit string against platform metrology glossary or Pint."""
    if unit is None or not unit.strip():
        return True
    cleaned = unicodedata.normalize("NFKC", unit.strip())
    if cleaned.casefold() in _CUSTOM_UNITS:
        return True
    try:
        _unit_registry().parse_expression(cleaned)
    except Exception:
        return False
    return True


def _normalize_number_variants(value: float | int | str) -> set[str]:
    raw = str(value).strip().replace(",", "")
    variants = {raw}
    try:
        f = float(raw)
        variants.add(f"{f:g}")
        if raw.startswith("0."):
            variants.add(raw[1:])  # .97
        if f.is_integer():
            variants.add(str(int(f)))
    except ValueError:
        pass
    return variants


def _number_appears_in_context(value: float | int | str, context_text: str) -> bool:
    variants = _normalize_number_variants(value)
    cleaned_ctx = context_text.replace(",", "")
    for var in variants:
        if var in cleaned_ctx:
            return True
    # Also compare parsed float values in context tokens
    try:
        target = float(str(value).replace(",", ""))
    except ValueError:
        return False
    for tok in _NUMERIC_RE.findall(cleaned_ctx):
        try:
            if abs(float(tok) - target) <= 1e-12:
                return True
        except ValueError:
            continue
    return False


_EQ_NUM_RE = re.compile(r"\((\d+[a-z]?)\)|\beq(?:uation)?s?\.?\s*\(?(\d+[a-z]?)\)?", re.IGNORECASE)


def verify_table_cell_quote(quote: str, page_text: str) -> bool:
    """Numeric check for table evidence: every number of the quote occurs on the page.

    Table cells are rebuilt by the model from several extracted cells, so literal matching is too
    strict; the numbers must match and at least half of the words (3+ letters) must occur on the page.
    """
    nums = _NUMERIC_RE.findall(quote)
    if not nums:
        return False
    if not all(_number_appears_in_context(n, page_text) for n in nums):
        return False
    words = {w.casefold() for w in re.findall(r"[A-Za-z]{3,}", quote)}
    if not words:
        return True
    page_cf = page_text.casefold()
    return sum(w in page_cf for w in words) / len(words) >= 0.5


def verify_equation_locator(locator: str, page: Any) -> bool:
    """Equation evidence is math, not extractable text: require its equation number on the page."""
    nums = {a or b for a, b in _EQ_NUM_RE.findall(locator)}
    if not nums:
        return False
    on_page = {str(e.get("eq_number")) for e in getattr(page, "equations", ()) if e.get("eq_number")}
    return any(n in on_page or f"({n})" in page.text for n in nums)


def check_latex_syntax(latex: str) -> list[str]:
    """Check balanced braces and non-empty LaTeX equation string."""
    errors: list[str] = []
    if not latex.strip():
        return ["Empty LaTeX expression"]
    depth = 0
    i = 0
    while i < len(latex):
        ch = latex[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                errors.append("Unmatched closing brace '}' in LaTeX")
                break
        i += 1
    if depth > 0:
        errors.append("Unclosed opening brace '{' in LaTeX")
    if latex.count("\\left") != latex.count("\\right"):
        errors.append("Unbalanced \\left / \\right delimiters in LaTeX")
    return errors


@dataclass(frozen=True, slots=True)
class Gate1Issue:
    """Single deterministic verification failure in Gate 1."""

    item_ref: str
    code: str
    message: str
    page_pdf: int | None = None


@dataclass(frozen=True, slots=True)
class Gate1Report:
    """Full deterministic Gate 1 verification report over Modules A-E."""

    passed: bool
    checked_quotes: int
    verified_quotes: int
    quote_pass_rate: float
    table_coverage: float
    equation_coverage: float
    issues: tuple[Gate1Issue, ...]
    flags: tuple[str, ...]
    failed_modules: tuple[str, ...]


def _iter_evidence_items(dr: Mapping[str, Any]) -> list[tuple[str, str, Mapping[str, Any]]]:
    """Yield (module_letter, item_ref, item_dict) for every evidence-bearing entry in A-E."""
    items: list[tuple[str, str, Mapping[str, Any]]] = []
    mod_a = dr.get("module_a", {})
    if isinstance(mod_a.get("problem"), Mapping):
        items.append(("A", "module_a.problem", mod_a["problem"]))
    if isinstance(mod_a.get("hypothesis"), Mapping):
        items.append(("A", "module_a.hypothesis", mod_a["hypothesis"]))
    setup = mod_a.get("setup", {})
    for group in ("devices", "targets", "illumination", "measurement", "datasets", "software"):
        for idx, elem in enumerate(setup.get(group, [])):
            items.append(("A", f"module_a.setup.{group}[{idx}]", elem))

    mod_b = dr.get("module_b", {})
    for group in ("terms", "symbols", "equations"):
        for idx, elem in enumerate(mod_b.get(group, [])):
            items.append(("B", f"module_b.{group}[{idx}]", elem))

    mod_c = dr.get("module_c", {})
    for group in ("procedures", "parameters", "normative_requirements", "acceptance_criteria"):
        for idx, elem in enumerate(mod_c.get(group, [])):
            items.append(("C", f"module_c.{group}[{idx}]", elem))

    mod_d = dr.get("module_d", {})
    for group in ("results", "comparisons"):
        for idx, elem in enumerate(mod_d.get(group, [])):
            items.append(("D", f"module_d.{group}[{idx}]", elem))

    mod_e = dr.get("module_e", {})
    for group in ("assumptions", "invariances", "limitations", "claims"):
        for idx, elem in enumerate(mod_e.get(group, [])):
            items.append(("E", f"module_e.{group}[{idx}]", elem))

    return items


def run_gate1(
    dr: Mapping[str, Any],
    prepared: PreparedDocument,
    *,
    min_quote_similarity: float = 0.97,
    min_table_coverage: float = 0.80,
) -> Gate1Report:
    """Run deterministic Gate 1 verification against prepared PDF pages (§18.6)."""
    issues: list[Gate1Issue] = []
    flags: set[str] = set()
    failed_modules: set[str] = set()

    # 1. Schema validation
    dr_schema = load_dr_schema()
    validator = jsonschema.Draft202012Validator(dr_schema)
    for err in sorted(validator.iter_errors(dr), key=lambda e: list(e.path)):
        path = ".".join(str(p) for p in err.path) if err.path else "$"
        mod = path.split(".")[0].replace("module_", "").upper() if path.startswith("module_") else "A"
        if mod in {"A", "B", "C", "D", "E"}:
            failed_modules.add(mod)
        issues.append(Gate1Issue(item_ref=path, code="schema_error", message=err.message))

    if issues:
        return Gate1Report(
            passed=False,
            checked_quotes=0,
            verified_quotes=0,
            quote_pass_rate=0.0,
            table_coverage=0.0,
            equation_coverage=0.0,
            issues=tuple(issues),
            flags=("schema_invalid",),
            failed_modules=tuple(sorted(failed_modules)),
        )

    page_by_pdf = {p.pdf_page: p for p in prepared.pages}
    checked_quotes = 0
    verified_quotes = 0

    for mod, ref, item in _iter_evidence_items(dr):
        ev_list = item.get("evidence", [])
        item_quote_texts: list[str] = []
        item_pages: list[int] = []

        for ev_idx, ev in enumerate(ev_list):
            checked_quotes += 1
            pg_num = int(ev["page_pdf"])
            quote = str(ev["quote"])
            locator = str(ev["locator"])
            q_kind = str(ev["quote_kind"])
            item_quote_texts.append(quote)
            item_pages.append(pg_num)

            page_obj = page_by_pdf.get(pg_num)
            if page_obj is None:
                failed_modules.add(mod)
                issues.append(
                    Gate1Issue(
                        item_ref=f"{ref}.evidence[{ev_idx}]",
                        code="invalid_page",
                        message=f"Declared page_pdf={pg_num} does not exist in prepared document",
                        page_pdf=pg_num,
                    )
                )
                continue

            matched, sim = verify_quote_on_page(quote, page_obj.text, min_similarity=min_quote_similarity)
            if not matched:
                # Printed-vs-PDF page confusion: accept an exact match on an adjacent page (ADR 0005).
                for delta in (-1, 1):
                    adj = page_by_pdf.get(pg_num + delta)
                    if adj is not None and verify_quote_on_page(quote, adj.text, min_similarity=1.0)[0]:
                        matched = True
                        flags.add("page_adjusted")
                        issues.append(
                            Gate1Issue(
                                item_ref=f"{ref}.evidence[{ev_idx}]",
                                code="page_adjusted",
                                message=f"Quote found on PDF p.{pg_num + delta}, declared p.{pg_num}",
                                page_pdf=pg_num + delta,
                            )
                        )
                        break
            if not matched and q_kind == "table_cell" and verify_table_cell_quote(quote, page_obj.text):
                matched = True
                flags.add("table_numeric_match")
                issues.append(
                    Gate1Issue(
                        item_ref=f"{ref}.evidence[{ev_idx}]",
                        code="table_numeric_match",
                        message="Table evidence verified numerically, not literally",
                        page_pdf=pg_num,
                    )
                )
            if not matched and q_kind == "equation" and verify_equation_locator(locator, page_obj):
                matched = True
                flags.add("equation_locator_match")
                issues.append(
                    Gate1Issue(
                        item_ref=f"{ref}.evidence[{ev_idx}]",
                        code="equation_locator_match",
                        message="Equation evidence verified by equation number; content pending visual check",
                        page_pdf=pg_num,
                    )
                )
            if matched:
                verified_quotes += 1
            else:
                failed_modules.add(mod)
                issues.append(
                    Gate1Issue(
                        item_ref=f"{ref}.evidence[{ev_idx}]",
                        code="quote_not_verbatim",
                        message=f"Quote not found verbatim on PDF p.{pg_num} (best sim={sim:.3f})",
                        page_pdf=pg_num,
                    )
                )

            if q_kind == "equation" and not any(
                k in locator.casefold() for k in ("eq", "(", "formula", "§", "annex")
            ):
                failed_modules.add(mod)
                issues.append(
                    Gate1Issue(
                        item_ref=f"{ref}.evidence[{ev_idx}]",
                        code="locator_mismatch",
                        message=f"quote_kind='equation' conflicts with locator {locator!r}",
                        page_pdf=pg_num,
                    )
                )

        # Numeric fidelity & units checks
        context_blobs = list(item_quote_texts)
        for pg_num in item_pages:
            p_obj = page_by_pdf.get(pg_num)
            if p_obj is not None:
                for tab in p_obj.tables:
                    context_blobs.append(str(tab["markdown"]))
                for eq in p_obj.equations:
                    context_blobs.append(str(eq["raw_text"]))
        combined_ctx = "\n".join(context_blobs)

        for num_field in ("value", "threshold"):
            val = item.get(num_field)
            if isinstance(val, (int, float)) and not isinstance(val, bool) and not _number_appears_in_context(
                val, combined_ctx
            ):
                failed_modules.add(mod)
                issues.append(
                    Gate1Issue(
                        item_ref=f"{ref}.{num_field}",
                        code="unverified_number",
                        message=f"Numeric value {val!r} not found in cited quote/table/equation",
                    )
                )

        if "payload" in item and isinstance(item["payload"], Mapping):
            pval = item["payload"].get("value")
            if (
                isinstance(pval, (int, float))
                and not isinstance(pval, bool)
                and not _number_appears_in_context(pval, combined_ctx)
            ):
                failed_modules.add(mod)
                issues.append(
                    Gate1Issue(
                        item_ref=f"{ref}.payload.value",
                        code="unverified_number",
                        message=f"Claim numeric value {pval!r} not found in cited quote/table",
                    )
                )
            p_unit = item["payload"].get("unit")
            if not is_valid_unit(p_unit):
                flags.add("unit_unresolved")
                issues.append(
                    Gate1Issue(
                        item_ref=f"{ref}.payload.unit",
                        code="unit_unresolved",
                        message=f"Unrecognized unit {p_unit!r}",
                    )
                )

        if "unit" in item and not is_valid_unit(item.get("unit")):
            flags.add("unit_unresolved")
            issues.append(
                Gate1Issue(
                    item_ref=f"{ref}.unit",
                    code="unit_unresolved",
                    message=f"Unrecognized unit {item.get('unit')!r}",
                )
            )

        # Prose hygiene & prohibitions in generated English text fields (never inside verbatim quotes)
        for prose_key in ("statement", "purpose", "action", "condition", "effect", "meaning"):
            txt = item.get(prose_key)
            if not isinstance(txt, str):
                continue
            if _FIRST_PERSON_RE.search(txt):
                failed_modules.add(mod)
                issues.append(
                    Gate1Issue(
                        item_ref=f"{ref}.{prose_key}",
                        code="first_person_prohibited",
                        message="Technical prose must be impersonal third-person",
                    )
                )
            if _LOCAL_PATH_RE.search(txt):
                failed_modules.add(mod)
                issues.append(
                    Gate1Issue(
                        item_ref=f"{ref}.{prose_key}",
                        code="local_path_prohibited",
                        message="Local paths or file extensions are forbidden in prose",
                    )
                )
            if _PLATFORM_REF_RE.search(txt):
                failed_modules.add(mod)
                issues.append(
                    Gate1Issue(
                        item_ref=f"{ref}.{prose_key}",
                        code="platform_leak_prohibited",
                        message="Platform entity IDs or names are forbidden in Modules A-E",
                    )
                )

    # LaTeX and symbol coverage in Module B
    defined_symbols = {str(s["symbol"]) for s in dr["module_b"]["symbols"]}
    for idx, eq in enumerate(dr["module_b"]["equations"]):
        latex_errs = check_latex_syntax(str(eq["latex"]))
        if latex_errs:
            flags.add("latex_invalid")
            failed_modules.add("B")
            for msg in latex_errs:
                issues.append(
                    Gate1Issue(item_ref=f"module_b.equations[{idx}].latex", code="latex_invalid", message=msg)
                )
        for var in eq.get("variables", []):
            if str(var) not in defined_symbols:
                flags.add("symbol_undefined")
                issues.append(
                    Gate1Issue(
                        item_ref=f"module_b.equations[{idx}].variables",
                        code="symbol_undefined",
                        message=f"Equation variable '{var}' missing from module_b.symbols",
                    )
                )

    # Table and equation coverage vs Pass 0
    table_nums = [
        num for p in prepared.pages for tab in p.tables for num in tab.get("numeric_values", [])
    ]
    extracted_nums_text = "\n".join(
        str(r.get("value", "")) for r in dr["module_d"]["results"]
    ) + "\n" + "\n".join(str(p.get("value", "")) for p in dr["module_c"]["parameters"])
    if table_nums:
        covered_t = sum(1 for n in table_nums if _number_appears_in_context(n, extracted_nums_text))
        table_cov = covered_t / len(table_nums)
        if table_cov < min_table_coverage:
            flags.add("table_coverage_low")
            failed_modules.add("D")
    else:
        table_cov = 1.0

    p0_eq_nums = {str(eq["eq_number"]) for p in prepared.pages for eq in p.equations}
    if p0_eq_nums:
        extracted_eq_ids = " ".join(str(eq["id"]) for eq in dr["module_b"]["equations"])
        covered_eq = sum(1 for num in p0_eq_nums if num in extracted_eq_ids)
        eq_cov = covered_eq / len(p0_eq_nums)
        if eq_cov < 1.0:
            flags.add("equation_coverage_low")
    else:
        eq_cov = 1.0

    quote_rate = (verified_quotes / checked_quotes) if checked_quotes else 1.0
    blocking_codes = {
        "schema_error",
        "invalid_page",
        "quote_not_verbatim",
        "unverified_number",
        "locator_mismatch",
        "latex_invalid",
        "first_person_prohibited",
        "local_path_prohibited",
        "platform_leak_prohibited",
    }
    has_blocking = any(i.code in blocking_codes for i in issues)
    return Gate1Report(
        passed=not has_blocking,
        checked_quotes=checked_quotes,
        verified_quotes=verified_quotes,
        quote_pass_rate=quote_rate,
        table_coverage=table_cov,
        equation_coverage=eq_cov,
        issues=tuple(issues),
        flags=tuple(sorted(flags)),
        failed_modules=tuple(sorted(failed_modules)),
    )


@dataclass(frozen=True, slots=True)
class Gate2Report:
    """Gate 2 reconciliation outcome after Pass 2 audit (and optional Pass 2b arbitration)."""

    passed: bool
    kept_refs: tuple[str, ...]
    discarded_refs: tuple[str, ...]
    disputed_refs: tuple[str, ...]
    arbitration_needed_refs: tuple[str, ...]
    omission_retry_needed: bool
    low_confidence: bool
    discard_rate: float


_AUTO_DISCARD_VERDICTS = frozenset(
    {"unsupported", "wrong_value", "wrong_unit", "wrong_locator", "quote_not_verbatim"}
)
_DISCREPANCY_VERDICTS = frozenset(
    {"partially_supported", "missing_condition", "overgeneralized", "wrong_origin"}
)


def run_gate2(
    audit_verdict: Mapping[str, Any],
    *,
    arbitrator_verdict: Mapping[str, Any] | None = None,
    max_discard_rate: float = 0.10,
) -> Gate2Report:
    """Reconcile Pass 2 audit verdicts and Pass 2b arbitrator resolutions (§18.6)."""
    audit_schema = load_audit_schema()
    jsonschema.Draft202012Validator(audit_schema).validate(audit_verdict)

    arb_by_ref: dict[str, Mapping[str, Any]] = {}
    if arbitrator_verdict is not None:
        for res in arbitrator_verdict.get("resolutions", []):
            arb_by_ref[str(res["item_ref"])] = res

    kept: list[str] = []
    discarded: list[str] = []
    disputed: list[str] = []
    arb_needed: list[str] = []

    for iv in audit_verdict["item_verdicts"]:
        ref = str(iv["item_ref"])
        verdict = str(iv["verdict"])
        if verdict == "supported":
            kept.append(ref)
        elif verdict in _AUTO_DISCARD_VERDICTS:
            discarded.append(ref)
        elif verdict in _DISCREPANCY_VERDICTS:
            if ref not in arb_by_ref:
                arb_needed.append(ref)
            else:
                res = arb_by_ref[ref]
                if bool(res["confirmed"]) and res["resolution"] in ("keep", "corrected"):
                    kept.append(ref)
                else:
                    disputed.append(ref)

    total = len(audit_verdict["item_verdicts"])
    discard_rate = ((len(discarded) + len(disputed)) / total) if total else 0.0
    low_confidence = discard_rate > max_discard_rate

    critical_omissions = sum(1 for o in audit_verdict["omissions"] if o["severity"] == "critical")
    major_omissions = sum(1 for o in audit_verdict["omissions"] if o["severity"] == "major")
    omission_retry = critical_omissions > 0 or major_omissions >= 2

    passed = (not arb_needed) and (not low_confidence) and (not omission_retry)
    return Gate2Report(
        passed=passed,
        kept_refs=tuple(kept),
        discarded_refs=tuple(discarded),
        disputed_refs=tuple(disputed),
        arbitration_needed_refs=tuple(arb_needed),
        omission_retry_needed=omission_retry,
        low_confidence=low_confidence,
        discard_rate=discard_rate,
    )
