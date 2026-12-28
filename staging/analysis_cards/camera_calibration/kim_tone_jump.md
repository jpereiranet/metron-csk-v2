# Kim tone jump and tone clipping

## Kim tone jump and tone clipping: what it measures {#what_it_measures}

Tone jump J: abrupt changes of step size on a ramp. Tone clipping C: ramps whose smallest steps vanish. Fields `kim_tone_jump_p95_max`, `kim_tone_jump_p95_mean`, `kim_tone_clipping_p05_min`.

## Kim tone jump and tone clipping: how it is computed {#computation}

Per ramp of the 3D grid, CIE76 differences between consecutive nodes. J is the 95th percentile of the absolute change between consecutive steps; C is the 5th percentile of the steps. J is reported as the worst and the mean over ramps. Grid of 9, without tone curve.

## Kim tone jump and tone clipping: which direction is worse {#direction}

Higher J is a more abrupt ramp. C near zero means stretches where the output hardly moves.

## Kim tone jump and tone clipping: reference range {#reference_range}

Among 1502 Adobe Standard DCP profiles (grid of 9, same detector versions): worst J: median 39, 75th percentile 48, 95th 74, maximum 112. No range for C.

## Kim tone jump and tone clipping: other things that produce it {#other_causes}

The coarse grid makes every step large; saturated ramps of the camera cube.

## Kim tone jump and tone clipping: what it does not show {#limitations}

Values on a 9 node grid are not comparable with thresholds published for dense ramps. Being a maximum, J can come from a single ramp.

## Kim tone jump and tone clipping: what to cross it with {#cross_check}

Neutral tone jumps, flat step fraction, matrix baseline.

## Kim tone jump and tone clipping: source {#source}

Implemented behaviour of camera_calibration (inspection detectors). Metric attributed to Kim, Bang and Choh (2010). The publication is the one the implementation names; it has not been checked against the original.
