# Marchessoux alpha

## Marchessoux alpha: what it measures {#what_it_measures}

Roughness of the step sizes along the ramps of the 3D grid. Field `marchessoux_alpha_stats`.

## Marchessoux alpha: how it is computed {#computation}

For each of the ramps along R, G and B, the CIEDE2000 differences between consecutive nodes are taken, then the absolute change from one step to the next; alpha is the 95th percentile of that per ramp. The statistics summarise alpha over all ramps. Grid of 9, without tone curve, not relative to the matrix.

## Marchessoux alpha: which direction is worse {#direction}

Higher alpha means step sizes that change more abruptly.

## Marchessoux alpha: reference range {#reference_range}

Among 1502 Adobe Standard DCP profiles (grid of 9, same detector versions): p95 of alpha: median 14.6, 75th percentile 16.6, 95th 20.1, maximum 28.

## Marchessoux alpha: other things that produce it {#other_causes}

The matrix and the CIELAB space themselves are not even; compare with `matrix_baseline.marchessoux_alpha_stats` of the same profile. Grid size changes the values.

## Marchessoux alpha: what it does not show {#limitations}

Not a visibility threshold. It does not tell smooth contrast from a defect.

## Marchessoux alpha: what to cross it with {#cross_check}

Matrix baseline, local peaks, granularity.

## Marchessoux alpha: source {#source}

Implemented behaviour of camera_calibration (inspection detectors). Metric attributed to Marchessoux and Rostang (2017). The publication is the one the implementation names; it has not been checked against the original.
