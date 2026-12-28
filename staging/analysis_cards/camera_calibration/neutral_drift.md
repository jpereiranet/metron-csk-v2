# Neutral axis drift

## Neutral axis drift: what it measures {#what_it_measures}

How far the camera greys come out from neutral. Fields `neutral_chroma_mean`, `neutral_chroma_max`.

## Neutral axis drift: how it is computed {#computation}

C* in CIELAB D50 of 17 greys from 0.05 to 0.95, using the camera neutral of D50 in a DCP, without tone curve. The app points out a maximum above 2.5; that limit is its own.

## Neutral axis drift: which direction is worse {#direction}

Higher chroma means tinted greys.

## Neutral axis drift: reference range {#reference_range}

Among 1502 Adobe Standard DCP profiles (grid of 9, same detector versions): mean C*: median 0.006, 75th percentile 0.013, 95th 0.025, maximum 128. The maximum is an outlier of the population.

## Neutral axis drift: other things that produce it {#other_causes}

A deliberate warm or cool look; tables that move zero saturation entries; a white balance that does not match the capture, which this figure cannot see.

## Neutral axis drift: what it does not show {#limitations}

It is computed from the profile alone: it does not show that the greys of a photograph are neutral.

## Neutral axis drift: what to cross it with {#cross_check}

White error of the forward matrix, chart neutral patches.

## Neutral axis drift: source {#source}

Implemented behaviour of camera_calibration (inspection detectors).
