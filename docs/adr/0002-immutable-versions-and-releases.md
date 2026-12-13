# ADR 0002 — Immutable entity versions and releases as sets

- **Status:** Accepted (2026-12-12)
- **Context:** v1 copied the whole registry per release and allowed one version per entity, with no foreign keys between relations and entities.
- **Decision:** Entities have a stable identity (`csk_core.entities`) and immutable version rows (`entity_versions`). A release is a set of `(entity_id, version)` pairs (`release_members`). Relations, documents and claims are referenced by foreign keys scoped to the release. Channels (`staging`, `production`) point to a release; publishing is one atomic pointer change and is reversible.
- **Consequences:** Releases are cheap to create and diff; published versions are never edited; status, visibility and review are columns enforced by row-level security.
- **Reference:** design §6.2.
