# AGENTS.md — `metron-csk-v2`

> **Metron CSK v2 — a knowledge, rules and procedure service for autonomous agents operating an imaging laboratory.**
> Sole consumer: software agents reaching it over MCP/HTTP from the laboratory applications (`camera_calibration`, `imageqa`, …). No human uses it directly.

These instructions apply to every agent and developer working in this repository. They derive from the design in `docs/design/DISENO_METRON_CSK_V2.md` (section numbers below refer to it). When an instruction here conflicts with the design document, this file wins until the design document is amended through an ADR.

## 1. Mission and purpose test

The system exists so that an agent can: **find** a procedure for a task, **instantiate** it with real context, **decide** with rules what is applicable, **verify** plans and results, **interpret and diagnose**, **explain** every decision, and **feed back** what happened (design §1, C1–C7).

Purpose test for any change: *does it make one of C1–C7 more correct, more verifiable or cheaper for an agent?* If not, it does not belong in the main line.

## 2. Relationship with the legacy repository (`metron-csk`)

- `metron-csk` (v1) is a **frozen, read-only reference**. Never edit it from this repository's work.
- Reuse happens **only** through documented import scripts in `scripts/import_v1_*.py` that read v1 read-only and write to `staging/` with `provenance.legacy` filled. No hand-copying of YAML, Markdown or SQL.
- What may be reused, how, and what is discarded is defined in `docs/01_REUSE_FROM_V1.md`. In particular: **v1 distillations (L4) are not reused**; they are regenerated with the pipeline of design §18.
- Never import, index or derive content from the legacy `knowledge-db` repository or from `camera-calibrations/research/src_examples/` (third-party code).
- Third-party content: no PDF files in this repository. Primary PDFs live in Zotero (tags `csk:corpus`, `csk:SRC-xxxxxx`) and are referenced by `zotero://select/library/items/<KEY>` plus DOI/ISBN/standard code.

## 3. Language policy (design §17)

- **English is canonical** for all knowledge, identifiers, keys, enums, slugs, anchors, code, comments, commit messages, tool descriptions and MCP instructions.
- Spanish (and future languages) are **derived translations** stored in the translation tables, linked to the hash of the English text they translate. A stale translation is never served as current.
- Authors may draft in Spanish in `staging/`; the English text is what gets reviewed and versioned.
- Working documents of the author under `docs/` (roadmap, analyses, ADRs) may be in Spanish. They are not published knowledge.
- Never put numbers, units, equations, identifiers or quoted source text through translation.

## 4. Knowledge model rules (design §5)

- Layers: **K1 contracts** (generated), **K2 logic** (rules, standards, diagnostics), **K3 procedures** (goals, methods), **K4 grounding** (sources, documents, claims), **K5 experience** (runtime statistics).
- Entity ids are immutable: `PREFIX-000001`. Versions are **immutable**; a release is a set of versions. Never update a published version in place.
- **K1 is generated**, never hand-written: capabilities from the application MCP manifest, algorithms/parameters from the application catalogs. A release fails if the manifest and the capability entities diverge.
- Every operational statement (threshold, order, default, convention) must trace to evidence: a verified claim (`CLM`), a standard, a traced experiment, or a **declared laboratory criterion** (ADR 0019).
- A declared laboratory criterion records who declared it and when, is always presented as the laboratory's own criterion and never as a norm, and cannot support `safety` or `compliance` rules or a compliance verdict.
- Production serves only `status IN ('reviewed','published')`. `draft`, `in_review` and `pending` never reach production.

## 5. Logic rules (design §7)

- Predicates are **JSON ASTs** over a closed operator set, never free strings and never Python `eval`/`ast` of user text.
- Evaluation is **four-valued**: `true | false | unknown | error`. An exception is `error`, never silently `unknown`.
- **Fail-closed**: `safety` and `compliance` rules may only declare `on_unknown` ∈ {`block`, `ask`}. A compliance verdict is `PASS`, `FAIL` or `INCONCLUSIVE`; missing data must never yield `PASS`.
- All variable names used by predicates, effects, rules and metrics must exist in the state vocabulary (`state_vars`). Unknown names are a publication error.
- The same release and the same facts must always produce the same decision and the same explanation, independent of the requested language.

## 6. Epistemic and editorial hygiene

- Technical prose is impersonal, third person. No first-person audit language ("I reviewed…", "we should…").
- Always separate **implemented behaviour**, **claim of the primary literature** and **open limitation**.
- No local file paths, file names (`.pdf`, `.md`) or tracking parameters (`?utm_…`) in the body text of knowledge documents. Maintenance provenance goes in front matter (`upstream_origin`) or provenance fields.
- Preserve source locators exactly: author-year citation, section `§`, equation number, table/figure, **printed** page.
- Every `##` heading of a knowledge document ends with a stable English `snake_case` anchor: `## 3. Mathematical formulation {#mathematical_formulation}`. A document with zero anchors is invalid.
- Every entity and document declares `product_modules`, `kaas_exposure` and `ip_clearance`. Separate proprietary formalisation from third-party copyrighted quotes (quotes ≤ 30 words).

## 7. LLM-assisted work (design §18)

- Distillation is performed through OpenRouter (or a local model for restricted documents) **only into `staging/`**.
- The model fills a **Distillation Record** (strict JSON schema, verbatim evidence); Markdown is rendered by code. Models never write free-form knowledge documents.
- Extractor and auditor must be different model families. Model ids come from configuration, never hard-coded; aliases (`~vendor/model-latest`) are forbidden in production runs.
- Every run records: exact model returned by the API, effective parameters, template version, input hash, token usage (incl. reasoning and cache), cost, latency.
- **No model output reaches `registry`-equivalent content as `reviewed` or `published`.** Equations, conventions (row vs column), units, observer/illuminant conditions and normative thresholds stay `verification_level: pending_visual_check` until checked against the original pages and the validators pass.
- Send documents with licence or confidentiality restrictions only with provider data-collection denied, or use the local pipeline.
- Secrets: API keys live in `.env` (git-ignored). Never write keys, tokens or user data in code, tests, logs or fixtures.

## 8. Engineering conventions

- **Environment:** always use the dedicated conda environment `metron-csk-v2` by default for installing dependencies and running Python, tests, pipelines, and tools in this repository (`conda activate metron-csk-v2` or `conda run -n metron-csk-v2 …`). Do not substitute it with the legacy `metron-csk` environment, a project `.venv`, or `uv run`/`uv sync` without explicitly configuring the `metron-csk-v2` conda environment.
- **Shell:** Windows PowerShell 5.1. No `&&`/`||` chaining; no POSIX-only flags.
- **Python** ≥ 3.11, typed (`mypy --strict` for `logic/` and `store/`), formatted and linted with `ruff` (line length 110).
- **Layout:** `src/metron_csk/` package; one subpackage per concern (see `README.md`). No circular imports; `logic/` has **no** database or network dependency.
- **Database:** PostgreSQL 17 with `vector`, `pg_trgm`, `unaccent`. Plain numbered SQL migrations under `db/migrations/` (`NNN_name.sql`), applied by a small runner; no ORM. Raw SQL via `psycopg` 3.
- **Schemas:** JSON Schemas under `schemas/`; every kind of entity and every predicate is validated against them before publication.
- **Tests:** `pytest`. The logic kernel requires property-based tests (`hypothesis`) and four-valued truth tables. Every bug fix adds a regression test. No merge with failing tests.
- **Determinism:** no wall-clock time, randomness or network in `logic/`. Randomness elsewhere takes an explicit seed.
- **Commits:** Conventional Commits (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`), English, one logical change each.
- **Decisions:** any change to this file's rules, the schema model or the logic semantics requires an ADR in `docs/adr/`.
- **Code navigation:** GitNexus is available for impact analysis before editing symbols; index this repository once it contains code (`analyze`) and run impact checks before refactors.

## 9. Security and exposure (design §14)

- Exposure levels `full | bounded | decision_only | eval_only` are enforced by database row-level security **and** the service layer. A query that bypasses the exposure helpers is a defect.
- `eval_only` rules return verdict and action, never the threshold or predicate.
- Runtime tables (`csk_runtime.*`, access log) are insert-only for the service role; corrections are new rows.
- Every request carries a real user and client identity; shared anonymous clients are not allowed outside local development.

## 10. Definition of done

A change is done when: tests pass; schemas and validators pass; docs/ADR updated if rules or semantics changed; no secret or local path leaked; the milestone checklist in `docs/00_ROADMAP.md` is updated; and, for any behaviour visible to an agent, an evaluation task in `benchmarks/` covers it (or an explicit note explains why not).
