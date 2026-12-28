# Volumetric coverage of a reference gamut

## Volumetric coverage of a reference gamut: what it measures {#what_it_measures}

How much of a reference gamut the profile reaches, and how much of the profile lies outside it.

## Volumetric coverage of a reference gamut: how it is computed {#computation}

With A the reference, B the profile and I their intersection, counted in voxels: `coverage_a_by_b` = I/A, `coverage_b_by_a` = I/B, `outside_a_fraction` = 1 - I/A, `outside_b_fraction` = 1 - I/B.

## Volumetric coverage of a reference gamut: which direction is worse {#direction}

Low I/A means reference colours that the profile does not reach. Low I/B only means the profile extends beyond the reference.

## Volumetric coverage of a reference gamut: reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population.

## Volumetric coverage of a reference gamut: other things that produce it {#other_causes}

Boundary method, voxel step, the choice of reference.

## Volumetric coverage of a reference gamut: what it does not show {#limitations}

A share of volume is not a share of the colours of a real collection.

## Volumetric coverage of a reference gamut: what to cross it with {#cross_check}

Lightness bands and hue sectors, palette and chart coverage.

## Volumetric coverage of a reference gamut: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
