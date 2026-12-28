# Tone jumps on the neutral axis

## Tone jumps on the neutral axis: what it measures {#what_it_measures}

Abrupt steps or reversals of lightness along the grey ramp. Row `tone_jump`.

## Tone jumps on the neutral axis: how it is computed {#computation}

65 samples of the neutral ramp (the camera neutral of D50 in a DCP, equal channels in an ICC), spaced by cube for linear codes, rendered with the tone curve. A sample is flagged when the second difference of L* exceeds the larger of 0.8 and the mean plus three standard deviations of that ramp, when L* goes down, or when a step exceeds 4.5 L*. `value` in the row is the largest L* step. The limits are choices of the app.

## Tone jumps on the neutral axis: which direction is worse {#direction}

A reversal or a larger step is worse. A perfectly linear profile steps about 1.81 L* per sample.

## Tone jumps on the neutral axis: reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population.

## Tone jumps on the neutral axis: other things that produce it {#other_causes}

A contrast curve raises the steps in the midtones on purpose; black or white clipping.

## Tone jumps on the neutral axis: what it does not show {#limitations}

The relative part of the threshold depends on the ramp itself, so counts of two profiles are not comparable. Only greys are looked at: jumps in chromatic ramps do not appear here.

## Tone jumps on the neutral axis: what to cross it with {#cross_check}

Tone curve audit, Kim tone jump, stage attribution.

## Tone jumps on the neutral axis: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
