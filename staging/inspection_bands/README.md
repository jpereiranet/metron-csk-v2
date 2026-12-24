# Inspection knowledge proposal (camera_calibration)

Status: **draft, not reviewed**. Nothing here is in a release.

Contents: 2 claims, 5 interpretation rules and 1 diagnostic over the `inspected_*` state variables declared in
`knowledge/vocabularies/camera_calibration.state_vars.yaml`. The thresholds are positions among 1502 Adobe
Standard DCP profiles; they flag rarity, not defects, and no rule blocks or gates a step.

To publish, after review:

1. Check each statement; set `verification_level: verified` on the claims.
2. Move the entries into `knowledge/catalog/camera_calibration/`, set `status: reviewed` and add the `review` block.
3. `conda run -n metron-csk-v2 python -m metron_csk.catalog_knowledge`, run the tests, publish the release.

Open points:

- `RUL-000006` still expects `jacobian_min_det` of the profile being exported, which no tool produces. The
  inspection does not feed it on purpose: the inspected profile may be a different one.
- The diagnostic causes are engineering hypotheses without literature grounding.
- The Spanish translations are model drafts (`method: llm`): review them and set `method: human`.
- Kim 2010 and Johnen 2017 distillations in staging are not used: they give no acceptance limits.
