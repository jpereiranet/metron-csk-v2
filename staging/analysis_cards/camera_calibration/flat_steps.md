# Flat step fraction

## Flat step fraction: what it measures {#what_it_measures}

The share of steps along the ramps where the output does not change: plateaus. Field `flat_step_fraction`.

## Flat step fraction: how it is computed {#computation}

Consecutive nodes of the 3D grid with a CIEDE2000 difference of 0.000001 or less, averaged over the three axes. Grid of 9, without tone curve.

## Flat step fraction: which direction is worse {#direction}

Higher means more of the range collapses into plateaus.

## Flat step fraction: reference range {#reference_range}

Among 1502 Adobe Standard DCP profiles (grid of 9, same detector versions): zero up to the 95th percentile, maximum 0.019. Any sizeable value is rare.

## Flat step fraction: other things that produce it {#other_causes}

Clipping in the tables or the matrix; negative values clamped.

## Flat step fraction: what it does not show {#limitations}

It does not include the tone curve, and small plateaus between nodes are missed.

## Flat step fraction: what to cross it with {#cross_check}

Output clipping, tone curve flat segments, singular points.

## Flat step fraction: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
