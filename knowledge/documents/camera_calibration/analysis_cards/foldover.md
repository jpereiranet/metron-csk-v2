# Foldover and det J

## Foldover and det J: what it measures {#what_it_measures}

Places where the transform turns over: two different inputs cross and the colour order reverses, so it cannot be inverted there. Row `foldover` (conflicts) and the `topology` block (`foldover_ratio`, `min_jacobian_det`).

## Foldover and det J: how it is computed {#computation}

J is the 3x3 Jacobian of XYZ D50 against camera RGB, by central differences. The expected sign of det J is that of its median; a point is a foldover when det J has the opposite sign beyond a numerical noise floor. Two audits exist. The `foldover` row uses the judged grid from 0.02 to 0.98 and includes the tone curve. The `topology` block uses 0.05 to 0.95 without tone curve, takes the worse of the two illuminants of a dual profile, and for an ICC with a PCS table certifies each cell with Bernstein bounds instead of sampling. Their figures need not agree.

## Foldover and det J: which direction is worse {#direction}

More flagged points, or det J further past zero, is worse.

## Foldover and det J: reference range {#reference_range}

Among 1502 Adobe Standard DCP profiles (grid of 9, same detector versions): `foldover_fraction`: median 0, 75th percentile 0.0063, 95th 0.048, maximum 0.12. `topology_foldover_ratio`: median 0, 75th 0.0052, 95th 0.071, maximum 0.10. Shipped profiles can fold in saturated corners. There is no reference range for ICC profiles.

## Foldover and det J: other things that produce it {#other_causes}

Gamut compression of very saturated colours; a strong look; clipping next to the point; grid size, which decides whether a small fold is sampled at all.

## Foldover and det J: what it does not show {#limitations}

Sampling can miss folds between nodes. A fold in camera codes that no real surface produces has no visible effect.

## Foldover and det J: what to cross it with {#cross_check}

Zone, stage attribution, patch support, singular points, round-trip multiple preimages.

## Foldover and det J: source {#source}

Implemented behaviour of camera_calibration (inspection detectors). Cell certification attributed to Johnen et al. (2013, 2017). The publication is the one the implementation names; it has not been checked against the original.
