# Lightness bands and hue sectors of the gamut comparison

## Lightness bands and hue sectors of the gamut comparison: what it measures {#what_it_measures}

Where the two gamuts differ. Fields `l_bands` and `hue_sectors`.

## Lightness bands and hue sectors of the gamut comparison: how it is computed {#computation}

The same voxel counts split into four L* bands of 25 units and twelve hue sectors of 30 degrees; each gives `coverage_a_by_b`, and the bands also `gci`.

## Lightness bands and hue sectors of the gamut comparison: which direction is worse {#direction}

A low coverage in a band or sector locates reference colours the profile does not reach.

## Lightness bands and hue sectors of the gamut comparison: reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population.

## Lightness bands and hue sectors of the gamut comparison: other things that produce it {#other_causes}

Small volumes at the ends of L* make those figures unstable.

## Lightness bands and hue sectors of the gamut comparison: what it does not show {#limitations}

Sectors do not separate chroma levels.

## Lightness bands and hue sectors of the gamut comparison: what to cross it with {#cross_check}

Palette and chart coverage zones, output clipping.

## Lightness bands and hue sectors of the gamut comparison: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
