# Patch support (chart data near the flags)

## Patch support (chart data near the flags): what it measures {#what_it_measures}

Whether the flagged colours have chart patches nearby, that is, whether the fit had data there. Field `patch_support` with `near`, `checked`, `data`.

## Patch support (chart data near the flags): how it is computed {#computation}

For the listed points (at most 80 per detector, the most severe), a patch is near when its distance in CIE u'v' is 0.02 or less. `data` is `patches` from half of the points, `no_patches` below a quarter, `mixed` between. The distance and the shares are choices of the app. It needs a D50 CGATS chart.

## Patch support (chart data near the flags): which direction is worse {#direction}

`no_patches` suggests extrapolation; `patches` suggests the conflict sits where there was data.

## Patch support (chart data near the flags): reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population.

## Patch support (chart data near the flags): other things that produce it {#other_causes}

Chromaticity ignores lightness, so a dark patch supports a light colour of the same u'v'.

## Patch support (chart data near the flags): what it does not show {#limitations}

It explains a profile only if the loaded chart is the one the profile was built from. It does not show that the patches were measured or captured well.

## Patch support (chart data near the flags): what to cross it with {#cross_check}

Fit error per patch, zone, stage attribution.

## Patch support (chart data near the flags): source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
