Source of truth for published knowledge, versioned in git. Everything here is validated and published as a release (milestone M2). Unreviewed material belongs in staging/.

## `catalog/`

The authored claims, standards, rules, diagnostics, report templates, goals and methods of every application,
with their translations. It is the source of `releases/*.json`; after editing it, rewrite them with:

```powershell
conda run -n metron-csk-v2 python -m metron_csk.catalog_knowledge
```

A published version is immutable: a change of content needs a new `version`. A translation keeps the hash of
the English text it was made from, so editing that text leaves it stale until it is reviewed.
