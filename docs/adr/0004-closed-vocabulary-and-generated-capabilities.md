# ADR 0004 — Closed state vocabulary and generated capability contracts

- **Status:** Accepted (2026-12-12)
- **Context:** Procedures, preconditions, effects, rules and metrics need a shared vocabulary; v1 used free-form names, so a misspelled variable was indistinguishable from missing context. Tool contracts were hand-written and drifted from the MCP server.
- **Decision:** All variable names live in `csk_logic.state_vars` with type, domain, unit and source. Predicates, effects and acceptance criteria may only reference declared variables (publication error otherwise). Capability entities (`CAP`) are generated from a manifest exported by each application's MCP server, including the variables each tool reads/writes and which output fields are metrics or facts. A release fails if manifest and capabilities diverge.
- **Consequences:** Applications must declare their state vocabulary and tool contracts (cross-repository change, milestone M3); agents can discover the vocabulary through `csk_describe_vocabulary`.
- **Reference:** design §6.4, §11.1.
