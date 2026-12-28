# Singularity (condition number kappa2)

## Singularity (condition number kappa2): what it measures {#what_it_measures}

Places where the transform almost collapses one direction of colour: some changes of the input barely change the output while others change it a lot. Row `singular`.

## Singularity (condition number kappa2): how it is computed {#computation}

kappa2 is the ratio of the largest to the smallest singular value of J, the Jacobian of XYZ D50 against camera RGB, on the judged grid with tone curve. A point is singular when it is not a foldover and kappa2 is above 100 or det J is zero within the noise floor. The limit of 100 is a choice of the app.

## Singularity (condition number kappa2): which direction is worse {#direction}

Higher kappa2 and a larger singular fraction mean a more anisotropic transform, with more noise amplification in some direction.

## Singularity (condition number kappa2): reference range {#reference_range}

Among 1502 Adobe Standard DCP profiles (grid of 9, same detector versions): singular fraction: median 0, 75th percentile 0.0066, 95th 0.017, maximum 1. kappa2 p95 over the judged points: median 17, 75th 26, 95th 53, maximum 288. There is no reference range for ICC profiles.

## Singularity (condition number kappa2): other things that produce it {#other_causes}

The camera matrix alone already has a condition of a few units; tone curve shoulders and toes compress directions; XYZ is not perceptual, so shadows weigh differently than they look.

## Singularity (condition number kappa2): what it does not show {#limitations}

It is not a measure of visible error or of the noise of a given capture.

## Singularity (condition number kappa2): what to cross it with {#cross_check}

Matrix condition, stage attribution, tone curve, flat step fraction.

## Singularity (condition number kappa2): source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
