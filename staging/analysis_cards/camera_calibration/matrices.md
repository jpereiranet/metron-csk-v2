# Matrix condition, noise amplification and white error

## Matrix condition, noise amplification and white error: what it measures {#what_it_measures}

How much the 3x3 matrices of the profile stretch noise and whether the forward matrix takes white to D50. Block `matrices`.

## Matrix condition, noise amplification and white error: how it is computed {#computation}

kappa2 is the ratio of the largest to the smallest singular value. Noise amplification is the root mean square of the singular values. White error is the relative distance between the matrix applied to (1,1,1) and D50 XYZ, computed for forward matrices only. ColorMatrix goes from XYZ to camera; ForwardMatrix from white balanced camera to XYZ D50. The app points out kappa2 above 50, a white error above 0.01 and a determinant of zero or less; these are its own limits.

## Matrix condition, noise amplification and white error: which direction is worse {#direction}

Higher condition and amplification mean more noise and more sensitivity to errors. White error should be near zero.

## Matrix condition, noise amplification and white error: reference range {#reference_range}

Among 1502 Adobe Standard DCP profiles (grid of 9, same detector versions): ColorMatrix1 condition: median 3.3, 95th percentile 4.2, maximum 14.5; amplification: median 1.11, 95th 1.39. ForwardMatrix1 condition: median 3.8, 95th 5.4, maximum 9.1; amplification: median 0.75, 95th 1.12.

## Matrix condition, noise amplification and white error: other things that produce it {#other_causes}

The spectral sensitivities of the camera; the scale of the matrix changes the amplification.

## Matrix condition, noise amplification and white error: what it does not show {#limitations}

It does not measure colour accuracy, and it does not include tables or curve.

## Matrix condition, noise amplification and white error: what to cross it with {#cross_check}

Singular points, neutral drift, fit error against the chart.

## Matrix condition, noise amplification and white error: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
