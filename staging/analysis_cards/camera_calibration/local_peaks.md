# Local peaks and irregularity

## Local peaks and irregularity: what it measures {#what_it_measures}

How many localized bumps and irregular lightness steps the tables add over the matrix of the same profile. Fields `local_peak_count` and `olson_step_exceedance_fraction` of `smoothness`.

## Local peaks and irregularity: how it is computed {#computation}

On a grid of 9 per axis from 0.05 to 0.95, cube root spaced, without tone curve. A peak is a node more than 2 CIELAB units from the degree 4 trend of its ramp, counted once per axis, so a node can count three times. Both figures are the excess over the matrix-only render (`matrix_baseline`). For a dual profile the illuminant with more peaks is reported.

## Local peaks and irregularity: which direction is worse {#direction}

More added peaks or a larger added fraction mean tables that bend the space more locally.

## Local peaks and irregularity: reference range {#reference_range}

Among 1502 Adobe Standard DCP profiles (grid of 9, same detector versions): added peaks: median 333, 75th percentile 454, 95th 593, maximum 808. Added irregular step fraction: median 0.14, 75th 0.15, 95th 0.17, maximum 0.22.

## Local peaks and irregularity: other things that produce it {#other_causes}

An intentional look; hue twists of a few degrees; the grid size, which changes the counts entirely.

## Local peaks and irregularity: what it does not show {#limitations}

Counts depend on the grid and cannot be compared across grid sizes. They do not show where the peaks are nor whether they are visible.

## Local peaks and irregularity: what to cross it with {#cross_check}

Granularity and its zone, table hue shift and step, Marchessoux alpha.

## Local peaks and irregularity: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
