# Analysis cards of the profile inspection (camera_calibration, tab 12)

Status: **reviewed by jose and published to `staging` on 2026-12-28** (release `2026.12.28-dev.2`). The released
copies are in `knowledge/documents/`; this folder is where they are edited. One card per analysis under
`camera_calibration/`. They describe
what each figure means so that the agent makes the diagnosis; they give no pass or fail state.

## How the text reaches the agent

No rule is needed: an agent asks for it. `csk_lookup` returns passages (at most 5, 900 characters each) and
`csk_get("DOC-...")` returns a whole card. `tests/test_analysis_cards.py` checks both in memory.

It does **not** arrive on production yet: the cards have been published to `staging` only.

## Review (by the person who has read the cards)

From the repository root:

```powershell
C:\Users\jose\anaconda3\envs\metron-csk-v2\python.exe -m metron_csk.authored_documents review staging/analysis_cards/camera_calibration/*.md --app camera_calibration --source analysis_cards --reviewer jose
```

```powershell
C:\Users\jose\anaconda3\envs\metron-csk-v2\python.exe -m metron_csk.catalog_knowledge
```

The first copies the cards to `knowledge/documents/` and records reviewer, date and text hash in
`knowledge/documents/reviews.yaml`. The second puts them in the two releases. Single files can be given instead
of the pattern. A card edited later is released only after it is reviewed again, as a new version. Publishing
the release is a further, separate step.

The application returns `DOC-analysis_cards-<file name>` beside each figure
(`inspection/analysis_cards.py` in camera_calibration).

## Sources

Definitions were read from the working tree of camera_calibration on 2026-12-28: `inspection/gamut_3d.py`,
`smoothness.py`, `dcp_inspector.py`, `icc_inspector.py`, `roundtrip_audit.py`, `_matrix_utils.py`,
`coverage.py`, `statistics.py`, `bands.py`, `diagnostic_table.py` and `data/dcp_reference_bands.json`. That
tree has uncommitted changes. Publications are named as the code names them and were not checked.

## Not covered

- Aristova and Green figures, the dual illuminant sweep, the HueSatMap table invariants and the structural
  preflight of the inspectors have no card.
