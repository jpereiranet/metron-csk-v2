# Jaccard index

## Jaccard index: what it measures {#what_it_measures}

Overlap of profile and reference gamut relative to everything either of them covers. Field `jaccard`.

## Jaccard index: how it is computed {#computation}

I / (A + B - I), with volumes counted in voxels, between 0 and 1.

## Jaccard index: which direction is worse {#direction}

1 means identical volumes; lower means they differ, in either direction.

## Jaccard index: reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population.

## Jaccard index: other things that produce it {#other_causes}

A profile much wider than the reference lowers it as much as a narrow one; voxel step and method.

## Jaccard index: what it does not show {#limitations}

It does not say which side is missing, where, or whether it matters.

## Jaccard index: what to cross it with {#cross_check}

Volumetric coverage, bands and sectors.

## Jaccard index: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
