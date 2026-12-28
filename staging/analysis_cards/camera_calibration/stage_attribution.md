# Stage attribution (caused_by)

## Stage attribution (caused_by): what it measures {#what_it_measures}

Which part of a DCP a flag needs in order to appear. Fields `caused_by`, `no_single_stage`; `stages` and `cause` in `diagnostic_rows`.

## Stage attribution (caused_by): how it is computed {#computation}

Each flagged point is rendered again without HueSatMap, without LookTable or without tone curve, one at a time. `caused_by` counts the points that stop being flagged without that stage; `cause` names the stage with the largest count. ICC profiles are not attributed.

## Stage attribution (caused_by): which direction is worse {#direction}

Not a quality figure. A large count for a stage says that removing it clears many flags.

## Stage attribution (caused_by): reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population.

## Stage attribution (caused_by): other things that produce it {#other_causes}

Stages interact: a point can count for several, or for none when the matrix or the combination is enough to flag it.

## Stage attribution (caused_by): what it does not show {#limitations}

A hypothesis, not a proof of cause: removing a stage also changes clipping and the neighbours that the test compares with. The matrix is never removed. The named stage may hold the intended style.

## Stage attribution (caused_by): what to cross it with {#cross_check}

Zone, patch support, table hue shift and step, tone curve audit.

## Stage attribution (caused_by): source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
