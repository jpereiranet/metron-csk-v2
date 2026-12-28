# Olson lightness steps

## Olson lightness steps: what it measures {#what_it_measures}

Size and regularity of the L* steps along the ramps. Fields `olson_max_lightness_step`, `olson_step_exceedance_fraction`, `olson_chord_rms_mean`.

## Olson lightness steps: how it is computed {#computation}

Absolute L* difference between consecutive nodes of each ramp. A step counts as irregular above the larger of 0.25 L* and twice the median step of its ramp; the fraction reported is the excess over the matrix-only render. Chord rms is the CIELAB departure of a ramp from the straight line between its ends. Both limits are choices of the app.

## Olson lightness steps: which direction is worse {#direction}

A larger maximum step or irregular fraction suggests more risk of banding.

## Olson lightness steps: reference range {#reference_range}

Among 1502 Adobe Standard DCP profiles (grid of 9, same detector versions): added irregular step fraction: median 0.14, 75th percentile 0.15, 95th 0.17, maximum 0.22. No range for the maximum step or the chord.

## Olson lightness steps: other things that produce it {#other_causes}

Grid spacing: nodes are far coarser than a code value, so the maximum step is large in any profile. Intentional contrast.

## Olson lightness steps: what it does not show {#limitations}

It does not predict visible banding in an image.

## Olson lightness steps: what to cross it with {#cross_check}

Flat step fraction, tone curve levels, local peaks.

## Olson lightness steps: source {#source}

Implemented behaviour of camera_calibration (inspection detectors). Attributed to Olson's work on banding visibility. The publication is the one the implementation names; it has not been checked against the original.
