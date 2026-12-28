# Zones of a detector (lightness, chroma, hue)

## Zones of a detector (lightness, chroma, hue): what it measures {#what_it_measures}

Where the flagged points of a detector fall. Fields `by_lightness`, `by_chroma`, `by_hue`; `zone` in `diagnostic_rows`.

## Zones of a detector (lightness, chroma, hue): how it is computed {#computation}

Judged and flagged points are counted per L* band of 25 units, per C* band (0, 10, 30, 60) and per 60 degree hue sector, with C* below 10 as neutral. The row names the zone with the highest flagged fraction when it has at least 5 judged points and exceeds 1.2 times the overall fraction.

## Zones of a detector (lightness, chroma, hue): which direction is worse {#direction}

Not a quality figure: it locates. A flag in neutrals or skin-like hues usually matters more than one at the edge of the camera cube, depending on the use.

## Zones of a detector (lightness, chroma, hue): reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population.

## Zones of a detector (lightness, chroma, hue): other things that produce it {#other_causes}

Few points in a zone give unstable fractions.

## Zones of a detector (lightness, chroma, hue): what it does not show {#limitations}

No named zone means no concentration, not no problem.

## Zones of a detector (lightness, chroma, hue): what to cross it with {#cross_check}

Patch support, the colours of the work to be reproduced.

## Zones of a detector (lightness, chroma, hue): source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
