# Output clipping

## Output clipping: what it measures {#what_it_measures}

The share of codes that the tables or the tone curve push onto the ProPhoto boundary, where several inputs become one colour. Field `output_clipped_fraction`; row `output_clipping`.

## Output clipping: how it is computed {#computation}

Over the nodes whose matrix-only colour is representable, the fraction whose rendered colour has a ProPhoto channel at 1 (within 0.0001) or at 0. Only computed for a DCP with tables or a tone curve.

## Output clipping: which direction is worse {#direction}

Higher means more of the camera range collapses at the output.

## Output clipping: reference range {#reference_range}

Among 1502 Adobe Standard DCP profiles (grid of 9, same detector versions): median 0.27, 75th percentile 0.32, 95th percentile 0.37, maximum 0.44. A quarter of the judged codes clipped is usual in that population.

## Output clipping: other things that produce it {#other_causes}

A contrasty tone curve or a look that raises saturation on purpose; the fineness of the grid, which samples the edges of the camera cube.

## Output clipping: what it does not show {#limitations}

The grid is uniform in camera codes, not in real scene colours: the figure is not the share of photographed colours that clip.

## Output clipping: what to cross it with {#cross_check}

Palette and chart coverage, flat step fraction, tone curve clipping points.

## Output clipping: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
