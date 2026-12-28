# Hausdorff and boundary distances

## Hausdorff and boundary distances: what it measures {#what_it_measures}

How far apart the surfaces of the two gamuts are. Fields `boundary_rms_ab`, `boundary_p95_ab`, `boundary_hausdorff_sampled`.

## Hausdorff and boundary distances: how it is computed {#computation}

Up to 300 vertices of each boundary (fixed random seed) are measured to the nearest triangle of the other, both ways. The three figures are the root mean square, the 95th percentile and the maximum of those distances, in CIELAB units.

## Hausdorff and boundary distances: which direction is worse {#direction}

Larger means surfaces further apart. It has no sign: it does not say which gamut is bigger.

## Hausdorff and boundary distances: reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population.

## Hausdorff and boundary distances: other things that produce it {#other_causes}

A single spike of the boundary sets the maximum; boundary method and sampling.

## Hausdorff and boundary distances: what it does not show {#limitations}

Being sampled, the maximum can miss the farthest point.

## Hausdorff and boundary distances: what to cross it with {#cross_check}

Volumetric coverage, hue sectors.

## Hausdorff and boundary distances: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
