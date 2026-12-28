# Palette and chart coverage

## Palette and chart coverage: what it measures {#what_it_measures}

How many colours of a list (a palette, or the chart patches) fall inside the profile gamut. Block `coverage` with `inside_fraction`, `outside_distance_de76`, `zones`, `worst_outside`.

## Palette and chart coverage: how it is computed {#computation}

Convex hull of the rendered camera cube faces (11 per edge) in CIELAB D50; a colour is inside when it violates no face. The distance of an outside colour is to the farthest violated face, in ΔE76. Palette and chart must be D50, CIE 1931 2 degrees. `inputs` says which files were used.

## Palette and chart coverage: which direction is worse {#direction}

A lower inside fraction and larger distances mean more listed colours out of reach.

## Palette and chart coverage: reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population.

## Palette and chart coverage: other things that produce it {#other_causes}

Output clipping and tone curve; a list measured under another condition.

## Palette and chart coverage: what it does not show {#limitations}

The hull fills concavities, so the inside share is an upper bound and the distance a lower bound. Being inside does not mean being reproduced accurately.

## Palette and chart coverage: what to cross it with {#cross_check}

Volumetric coverage, output clipping, fit error of the chart.

## Palette and chart coverage: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
