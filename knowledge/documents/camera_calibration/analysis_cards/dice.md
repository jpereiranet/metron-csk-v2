# Dice coefficient

## Dice coefficient: what it measures {#what_it_measures}

Another overlap figure between profile and reference gamut. Field `dice`.

## Dice coefficient: how it is computed {#computation}

2I / (A + B), between 0 and 1. It equals 2J/(1+J) for the Jaccard index J, so it carries no extra information.

## Dice coefficient: which direction is worse {#direction}

1 means identical volumes; lower means less overlap.

## Dice coefficient: reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population.

## Dice coefficient: other things that produce it {#other_causes}

The same as for Jaccard.

## Dice coefficient: what it does not show {#limitations}

The same as for Jaccard.

## Dice coefficient: what to cross it with {#cross_check}

Jaccard, volumetric coverage.

## Dice coefficient: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
