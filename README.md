# Metron CSK v2

Knowledge, rules and procedures service ("KaaS") for autonomous agents operating an imaging laboratory. Neuro-symbolic: the agent interprets intent and writes; Metron decides applicability, thresholds and compliance deterministically, and explains every decision.

- Design: `docs/design/DISENO_METRON_CSK_V2.md`
- **Decision points (how agents get decisions from Metron): [`docs/DELIBERACION.md`](docs/DELIBERACION.md)**
- Roadmap and milestones: `docs/00_ROADMAP.md`
- What is reused from v1 and how: `docs/01_REUSE_FROM_V1.md`
- Rules for contributors and agents: `AGENTS.md`

## Status

Pre-alpha. Milestones M0–M3 complete; Milestone M4 (distillation factory) pipeline implemented (pending gold-set annotation & live model benchmark).

## Layout

```
metron-csk-v2/
├── AGENTS.md              # rules for agents and developers
├── docs/                  # roadmap, reuse plan, ADRs, design
├── db/migrations/         # numbered SQL migrations (PostgreSQL 17)
├── schemas/               # JSON Schemas: entities, predicates, plans, distillation record
├── knowledge/             # source of truth for published knowledge (entities, documents)
├── staging/               # everything unreviewed: imports, LLM output, mining candidates
├── src/metron_csk/
│   ├── logic/             # predicate AST + four-valued evaluator (pure, no I/O)
│   ├── store/             # database access, releases, publisher, validators
│   ├── capabilities/      # MCP manifest ingestion, state vocabulary
│   ├── distill/           # literature distillation pipeline (design §18)
│   ├── mining/            # trace mining v2 (design §10)
│   ├── i18n/              # translations, glossary, staleness checks
│   ├── engine/            # retrieval, planner, verifier, interpreter, explainer
│   ├── api/               # HTTP API (FastAPI)
│   └── mcp/               # MCP server exposing the csk_* tools
├── scripts/               # import_v1_*.py, maintenance, CLI helpers
├── benchmarks/            # agent task suites and gold sets
└── tests/
```

## Quick start (once M0 is complete)

```powershell
conda activate metron-csk-v2
pip install -e ".[dev]"
pytest
```

## Licence and data

No third-party PDFs are stored here. Primary sources live in Zotero and are referenced by key, DOI or standard code.
