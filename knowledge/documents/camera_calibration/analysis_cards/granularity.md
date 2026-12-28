# Granularity

## Granularity: what it measures {#what_it_measures}

How far single grid colours depart from the smooth trend of their own ramp: local unevenness of the transform. Row `granularity`; fields `fraction` and `statistics.distribution`.

## Granularity: how it is computed {#computation}

Each line of the grid along R, G and B is rendered to CIELAB D50 and fitted with a polynomial of degree 4 at most (a ramp needs 6 judged nodes). The departure of a node is the CIELAB Euclidean distance to the fit. In a DCP with tables, the departure of the render without tables (matrix and curve) is subtracted first. The node takes the worst of the three axes and is flagged above 2.0 CIELAB units. The fraction is flagged nodes over judged nodes. The 2.0 threshold is a choice of the app, not a published limit.

## Granularity: which direction is worse {#direction}

A larger fraction and a larger 95th percentile of the departure mean a more uneven transform.

## Granularity: reference range {#reference_range}

Among 1502 Adobe Standard DCP profiles (grid of 9, same detector versions): fraction: median 0.49, 75th percentile 0.54, 95th percentile 0.59, maximum 0.71. Departure p95 (CIELAB): median 5.8, 75th 6.8, 95th 8.1, maximum 9.7. Flagged nodes are common in shipped profiles.

## Granularity: other things that produce it {#other_causes}

Intentional hue and saturation style in the tables; a coarse grid, where a degree 4 trend cannot follow a real bend; nearby clipping.

## Granularity: what it does not show {#limitations}

A flagged node is not a visible artefact nor an error against any colour reference. It does not show which divisions of a table cause it.

## Granularity: what to cross it with {#cross_check}

Stage attribution, zone, patch support, local peaks, Marchessoux alpha.

## Granularity: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
