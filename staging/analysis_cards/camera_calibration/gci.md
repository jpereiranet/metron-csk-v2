# GCI (gamut comparison index)

## GCI (gamut comparison index): what it measures {#what_it_measures}

A single figure for how much two gamuts overlap in both directions. Field `gci`.

## GCI (gamut comparison index): how it is computed {#computation}

`coverage_a_by_b` times `coverage_b_by_a`, between 0 and 1.

## GCI (gamut comparison index): which direction is worse {#direction}

1 means the same volume occupied; lower means missing colours, extra colours, or both.

## GCI (gamut comparison index): reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population.

## GCI (gamut comparison index): other things that produce it {#other_causes}

Anything that changes either coverage, including a profile much larger than the reference.

## GCI (gamut comparison index): what it does not show {#limitations}

It does not separate shortfall from excess: read both coverages.

## GCI (gamut comparison index): what to cross it with {#cross_check}

Volumetric coverage.

## GCI (gamut comparison index): source {#source}

Implemented behaviour of camera_calibration (inspection detectors). The implementation attributes the indices to Deshpande and co-authors. The publication is the one the implementation names; it has not been checked against the original.
