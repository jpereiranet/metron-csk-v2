# ADR 0001 — English is the canonical language of knowledge

- **Status:** Accepted (2026-12-12)
- **Context:** The sole consumer is a language-model agent; primary sources (standards, papers) are mostly English; Spanish content costs more tokens and doubles translation hops when citing sources. The product must also serve Spanish-speaking users.
- **Decision:** All published knowledge, identifiers, tool descriptions and MCP instructions are written in English. Other languages are derived translations stored in `csk_core.translations`, linked to the hash of the English text, with a controlled glossary. Authors may draft in Spanish in `staging/`; English is what is reviewed and versioned.
- **Consequences:**
  - Stale translations are detected automatically and never served as current.
  - User-facing text (rule messages, report templates) requires human-reviewed translations before publication.
  - v1 L4 distillations are regenerated from the original sources instead of translated back.
  - A release in production only admits `canonical_lang = en`.
- **Reference:** design §17.
