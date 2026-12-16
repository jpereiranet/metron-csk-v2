# ADR 0006: Per-item publication with automatic approval for the development channel

- Status: accepted
- Date: 2026-12-16

## Context

The system needs real K4 content to validate the whole loop (acquisition over MCP, traces, mining). Human
review of every distilled document is not available yet, and the gold set that measures the per-item
auditor has not been labelled. The author requested automatic approval of pending documents for the
development and experimentation phase.

## Decision

1. A distilled document is rendered only from items that passed Gate 1 **and** were judged `supported`
   by the independent per-item audit. Rejected, disputed and unaudited items are left out.
2. Such documents, and watched documentation (playbooks), are stored as `status = reviewed` with
   `frontmatter.approval.mode = auto_dev`. Their `verification_level` stays `pending_visual_check`.
3. `auto_dev` documents are never served on the `production` channel: passage search and document reads
   exclude them in both backends. `metron-studio publish` only publishes to `staging`.
4. Mined methods that pass the agent-executable gate are included in staging releases as `reviewed`.
   They are members of the staging release only.
5. The deployment, not the client, selects the channel: `METRON_CSK_CHANNEL` overrides the channel
   requested at login and the channel carried in a token.

## Consequences

- `reviewed` on a staging document does **not** mean human-reviewed. Agents receive the verification
  level with every passage.
- Promoting anything to production requires a separate decision: human review or a measured auditor
  precision (gold set), and a release without `auto_dev` content.
- Watched playbooks are published in their authoring language (Spanish). This is a development
  exception to ADR 0001; production still requires English canonical text.
