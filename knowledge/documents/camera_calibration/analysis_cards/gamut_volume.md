# Gamut volume

## Gamut volume: what it measures {#what_it_measures}

The volume of CIELAB that the profile output reaches. Fields `volume_b` (profile), `volume_a` (reference).

## Gamut volume: how it is computed {#computation}

The faces of the camera RGB cube (11 points per edge by default over MCP) are rendered with tables and tone curve at the first calibration illuminant. A boundary is built around the points (convex hull by default; SMGBD, alpha shape or modified hull on request) and filled with voxels (step 3.5 by default, enlarged above 35000 voxels). Units are cubic CIELAB units. References: sRGB, Adobe RGB, ProPhoto RGB and Pointer's real surface colours.

## Gamut volume: which direction is worse {#direction}

Neither larger nor smaller is better in itself.

## Gamut volume: reference range {#reference_range}

No reference range: this figure is not in the Adobe Standard population.

## Gamut volume: other things that produce it {#other_causes}

Tone curve, clipping, look, boundary method and voxel step. The convex hull fills concavities.

## Gamut volume: what it does not show {#limitations}

The camera cube contains codes that no real scene produces, so the volume is not a property of what will be photographed. It says nothing about accuracy.

## Gamut volume: what to cross it with {#cross_check}

Volumetric coverage, palette and chart coverage, output clipping.

## Gamut volume: source {#source}

Implemented behaviour of camera_calibration (inspection detectors). Reference surface gamut from Pointer (1980). The publication is the one the implementation names; it has not been checked against the original.
