# Round-trip delta E00

## Round-trip delta E00: what it measures {#what_it_measures}

Whether a colour can be taken through the profile and back. Block `roundtrip`.

## Round-trip delta E00: how it is computed {#computation}

With a native inverse (ICC B2A table or analytic matrix), ΔE00 between the colour of a code and the colour after inverse and forward. A DCP has no inverse: up to 27 codes are inverted numerically from three seeds, a solution counts when the XYZ residual is 0.002 or less, and ΔE00 is computed on those only. `inverse_kind` says which case applies.

## Round-trip delta E00: which direction is worse {#direction}

With a native inverse, higher ΔE00 is a worse inverse table. With the numerical solver, look at `inverse_convergence_ratio` (lower is worse) and `multiple_preimage_ratio` (above zero means two inputs give one colour).

## Round-trip delta E00: reference range {#reference_range}

Among 1502 Adobe Standard DCP profiles (grid of 9, same detector versions): ΔE00 p95: median below 0.000001, 95th percentile below 0.000001, maximum 0.068, all with the numerical solver.

## Round-trip delta E00: other things that produce it {#other_causes}

Solver seeds and tolerance; clipping, which is left out of the sample when tables exist.

## Round-trip delta E00: what it does not show {#limitations}

With the numerical solver a near zero ΔE00 is expected by construction and shows nothing about the accuracy of the profile. It is not an error against a chart.

## Round-trip delta E00: what to cross it with {#cross_check}

Foldover, singular points.

## Round-trip delta E00: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
