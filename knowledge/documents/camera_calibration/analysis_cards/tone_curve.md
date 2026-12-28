# Tone curve levels, clipping and C0/C1 jumps

## Tone curve levels, clipping and C0/C1 jumps: what it measures {#what_it_measures}

The shape of the one dimensional curve of the profile. Block `tone_curve_audit`, absent when the profile carries no curve.

## Tone curve levels, clipping and C0/C1 jumps: how it is computed {#computation}

513 samples. A segment is decreasing below a slope of -0.000001 and flat at a slope of 0.001 or less. Black or white clipping points are flat runs at 0 or 1 that cover at least 1 % of the range. Shadow and highlight compression are one minus the mean gain over the first and last fifth. Effective levels count the distinct output codes of a 10 bit ramp written in 8 bit and of a 16 bit ramp in 16 bit. C0 and C1 jumps, a jump of value above 0.0001 or of slope above 0.05 at the breakpoint, are computed only for ICC parametric curves of types 3 and 4; zero elsewhere means not applicable.

## Tone curve levels, clipping and C0/C1 jumps: which direction is worse {#direction}

Decreases are reversals. More flat range and fewer effective levels mean more tonal loss. Compression of shadows or highlights is a design choice, not a defect by itself.

## Tone curve levels, clipping and C0/C1 jumps: reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population.

## Tone curve levels, clipping and C0/C1 jumps: other things that produce it {#other_causes}

The intended rendering: a photographic S curve compresses both ends on purpose.

## Tone curve levels, clipping and C0/C1 jumps: what it does not show {#limitations}

It does not include the effect of the tables, and does not say whether the curve suits the purpose.

## Tone curve levels, clipping and C0/C1 jumps: what to cross it with {#cross_check}

Neutral tone jumps, output clipping, stage attribution.

## Tone curve levels, clipping and C0/C1 jumps: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
