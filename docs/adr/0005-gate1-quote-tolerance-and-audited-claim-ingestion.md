# ADR 0005 — Gate 1 quote tolerance and audited-only claim ingestion

- Status: accepted
- Date: 2026-12-15
- Context: audit `docs/AUDITORIA_2026-12-15.md` (C4)

## Context

None of the 72 staged distillations passed Gate 1. A measurement over 20 sources (3,092 quotes, compared
with the real PDF text) showed that about 10 percentage points of rejected quotes were false negatives
of the gate or prompt, not model errors:

- PDF text extraction drops line-break hyphens (`rg-chromaticity` becomes `rgchromaticity`) while the
  model keeps them (3.2 %).
- The declared `page_pdf` was off by one relative to the page that contains the quote (6.7 %).

Separately, 600 of 700 extracted claims were never audited in Pass 2, and claims that Gate 2 discarded
or disputed were still ingested.

## Decision

1. `verify_quote_on_page` additionally compares quotes with whitespace and hyphen characters removed,
   only when the squashed quote has at least 20 characters (guard against false positives).
2. Gate 1 accepts an **exact** match on the adjacent PDF page (±1). It records the non-blocking issue
   `page_adjusted` and the flag `page_adjusted`; the declared page stays recorded as a data defect.
3. The P1 prompt states that `page_pdf` is the `N` of the `=== PDF p.N` marker and `page_printed` the
   printed number, never swapped.
4. Ingestion (`build_release_from_staging.py --claim-policy audited`, default) loads only claims that
   Gate 2 kept or the independent audit judged `supported`. `all` remains available for diagnostics.
   Excluded claims are counted by reason (`unaudited`, `discarded`, `disputed`, `rejected`).

Nothing changes the fail-closed stance: tolerance never turns a missing quote into a pass, and ingested
content remains `draft` / `pending_visual_check`.

## Consequences

- Re-gating the 20 sampled records raised verified quotes from 74.5 % to 81.8 %; still 0 records pass
  because Gate 1 is binary per document and other blocking codes remain (`quote_not_verbatim` from
  paraphrased or table-derived quotes, `symbol_undefined`, `unit_unresolved`, `first_person_prohibited`).
- Only 78 claims of the staged output are eligible under the `audited` policy.
- **Deferred (needs its own design):** per-item gating (discard the failing item instead of the whole
  document), a numeric rather than literal check for table and equation evidence, and auditing every
  claim in Pass 2 instead of a sample. Existing records were extracted with the previous prompt and
  need re-extraction to benefit from item 3.
