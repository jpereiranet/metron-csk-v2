# Judged grid (representable fraction, coverage row)

## Judged grid (representable fraction, coverage row): what it measures {#what_it_measures}

The share of the inspection grid on which the 3D detectors (granularity, foldover, singular points) could work at all. Field `representable_fraction`; row `coverage`.

## Judged grid (representable fraction, coverage row): how it is computed {#computation}

A grid of camera codes with `grid_size` nodes per axis (9 by default, at least 5), from 0.02 to 0.98, spaced by cube root for linear codes. In a DCP with tables or a tone curve, a node is left out when its matrix-only colour is not inside ProPhoto RGB with a margin of 0.02, or when the rendered colour lands on the ProPhoto boundary. ICC profiles and matrix-only DCPs keep every node.

## Judged grid (representable fraction, coverage row): which direction is worse {#direction}

Lower means that less of the transform was looked at. It is not a quality figure of the profile.

## Judged grid (representable fraction, coverage row): reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population. The app treats less than 0.10 as too little for a zero count to mean anything; that threshold is a provisional choice of the app, not a published one.

## Judged grid (representable fraction, coverage row): other things that produce it {#other_causes}

The camera matrix itself (saturated camera codes often fall outside ProPhoto) and output clipping by tables or curve.

## Judged grid (representable fraction, coverage row): what it does not show {#limitations}

Zero conflicts on a small judged share does not show that the transform is free of them. A high share says nothing about conflicts either.

## Judged grid (representable fraction, coverage row): what to cross it with {#cross_check}

Output clipping, and the matrix figures.

## Judged grid (representable fraction, coverage row): source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
