# Density and SWE: rules and derivations

This document is the authoritative description of how CryoPit turns density
measurements into a resolved density column, derived bulk density, and SWE.
Measured density values remain distinct from derived values. CryoPit stores the
selected **density resolution method** with the pit so every derived product can
be reproduced later.

## Inputs

* **Section 05 interval densities**: up to three cutter profiles (A, B, Extra =
  Profile C) over depth intervals `top -> bottom` in centimeters above ground.
* **Section 07 per-layer densities** (optional): one density per stratigraphy
  layer. These are used only when no Section 05 interval densities exist.
* **HS**: total snow depth.
* **Density resolution method**: controls how overlaps and unmeasured depth are
  resolved before bulk density and SWE are calculated.

Density values must lie in 1-917 kg/m3. Zero and negative values are rejected
and never enter an average.

## Measured interval value

For a single entered interval, CryoPit first computes the arithmetic mean of the
profiles actually measured on that interval. Missing profiles are not invented.
For example, an interval containing A=220 and B=230 with no Extra measurement
has a measured interval mean of 225 kg/m3.

The profile figure uses mean plus/minus half-range whiskers for measured
replicates where applicable.

## Density resolution method

The selected method is stored in `meta.density_resolution_method` and is written
to density-derived CSV metadata. Existing pits that predate this setting use
`interval_precedence`, preserving historical CryoPit behavior.

### Interval precedence

This is CryoPit's original interval method.

1. Sort measured intervals surface to ground.
2. Reject inverted intervals (`top <= bottom`).
3. Resolve an overlap by giving precedence to the upper interval. The lower
   interval is clipped to the upper interval's bottom. A fully swallowed lower
   interval is dropped from the derived column.
4. Fill an interior gap with the arithmetic mean of the resolved intervals
   immediately above and below it.
5. Extend the highest resolved density to HS when there is a top-edge gap.
6. Extend the lowest resolved density to 0 cm when there is a bottom-edge gap.
7. Calculate bulk density and SWE by exact interval thickness weighting.

Typical `Source` values include:

* `measured`
* `measured (clipped)`
* `gap-filled (neighbor-mean)`
* `measured (extended to HS)`
* `measured (extended to 0)`
* `measured (extended to HS and 0)`, for a single interval stretched both ways

### Depth-grid averaging

This method resolves the column on a depth grid: overlaps are averaged and
every unmeasured depth takes the nearest measured density.

1. Build a regular **1 cm** depth grid across the full snow depth. If HS is not
   an integer number of centimeters, the final cell is shortened so the
   resolved column still covers exactly 0 to HS.
2. Add a cell edge at every sample's Top and Bottom and at the midpoint of
   every unmeasured gap between samples. No cell then straddles a sample
   boundary, so:
   * a sample thinner than 1 cm (an ice lens, a 70.6-70.9 cm cut) counts at
     its true thickness;
   * fractional boundaries are kept as entered (10.3-12.9 stays 10.3-12.9);
   * a gap splits exactly halfway between its two neighbours.

   With whole-centimeter samples and gaps of an even length this adds no
   edges, and the grid is the plain 1 cm grid.
3. For each cell, find all entered density intervals that cover it.
4. If one interval covers the cell, use its measured interval mean.
5. If multiple intervals overlap there, use the arithmetic mean of their
   measured interval means.
6. If no measurement covers a cell, use the value of the nearest populated
   cell in depth. This applies to interior gaps and edge gaps.
7. Calculate bulk density and SWE by thickness weighting the resolved cells.

The internal calculation is grid based, but CryoPit does **not** write one CSV
row per centimeter. Consecutive grid cells with identical value and provenance
are compressed back into Top/Bottom intervals for `density_gap_filled`. The CSV
therefore remains an interval product while preserving the depth-grid method.
Measured, overlap-averaged, and nearest-neighbor regions are not merged across
provenance boundaries even when their numerical densities happen to match.

Typical `Source` values include:

* `measured`
* `overlap-averaged`
* `gap-filled (nearest-neighbor)`
* `gap-filled (nearest-neighbor to HS)`
* `gap-filled (nearest-neighbor to 0)`

The CSV header records both `depth_grid_averaging` and the 1 cm grid spacing.

### Interval averaging

This method uses exact interval geometry without a depth grid.

1. Collect every measured Top and Bottom boundary.
2. Split the measured column at those real boundaries.
3. For each resulting interval, identify all measurements that cover it.
4. If one measurement covers the interval, keep its measured interval mean.
5. If multiple measurements overlap there, average their measured interval
   means locally.
6. Fill an interior gap with the arithmetic mean of the resolved intervals
   immediately above and below it.
7. Extend the nearest resolved density across top and bottom edge gaps.
8. Calculate bulk density and SWE by exact interval thickness weighting.

Typical `Source` values include:

* `measured`
* `overlap-averaged`
* `gap-filled (neighbor-mean)`
* edge-extension variants of the measured or overlap-resolved interval

This method therefore differs from **Interval precedence** only in overlap
handling, and differs from **Depth-grid averaging** only in how an interior gap
is filled: one neighbour-mean value across the whole gap, instead of each half
of the gap taking its nearer neighbour. Edge gaps give the same numbers in all
three methods; only the `Source` wording differs.

For contiguous samples (no interior gaps) all three methods give the same bulk
density and SWE whenever no samples overlap, and the two averaging methods give
the same result whenever samples overlap.

## Example showing the three methods

For HS = 100 cm and measurements:

| Top | Bottom | Density |
|---:|---:|---:|
| 100 | 70 | 200 |
| 80 | 50 | 300 |
| 40 | 20 | 400 |

there is a 10 cm overlap from 80-70 cm and a 10 cm gap from 50-40 cm.

**Interval precedence** resolves:

| Top | Bottom | Density | Source |
|---:|---:|---:|---|
| 100 | 70 | 200 | measured |
| 70 | 50 | 300 | measured (clipped) |
| 50 | 40 | 350 | gap-filled (neighbor-mean) |
| 40 | 0 | 400 | measured (extended to 0) |

Bulk density = **315 kg/m3** and SWE = **315 mm**.

**Depth-grid averaging** resolves, after contiguous cells are compressed:

| Top | Bottom | Density | Source |
|---:|---:|---:|---|
| 100 | 80 | 200 | measured |
| 80 | 70 | 250 | overlap-averaged |
| 70 | 50 | 300 | measured |
| 50 | 45 | 300 | gap-filled (nearest-neighbor) |
| 45 | 40 | 400 | gap-filled (nearest-neighbor) |
| 40 | 20 | 400 | measured |
| 20 | 0 | 400 | gap-filled (nearest-neighbor to 0) |

Bulk density = **320 kg/m3** and SWE = **320 mm**.

**Interval averaging** resolves:

| Top | Bottom | Density | Source |
|---:|---:|---:|---|
| 100 | 80 | 200 | measured |
| 80 | 70 | 250 | overlap-averaged |
| 70 | 50 | 300 | measured |
| 50 | 40 | 350 | gap-filled (neighbor-mean) |
| 40 | 0 | 400 | measured (extended to 0) |

Bulk density = **320 kg/m3** and SWE = **320 mm**.

The two averaging methods have the same integrated result in this symmetric
example but produce different gap-filled vertical profiles.

## Derived bulk density and SWE

For every method, CryoPit derives values from the method's fully resolved
column:

    bulk = sum(rho * thickness) / sum(thickness)
    SWE [mm] = sum(rho * thickness_cm) / 100

The overall values appear in the density CSV header, siteDetails, the live rail,
and the profile workflow.

Each measured profile A, B, and Extra is also resolved independently with the
same selected method. Its own `bulk_X`, `SWE_X`, and measured coverage are
written to the gap-filled density CSV. A wholly absent profile is omitted.

Measured coverage is the exact union of depths carrying original measurements,
so overlapping measurements are never double-counted as extra coverage.

## The `density_gap_filled` CSV

The raw `density` CSV is the measurement record. `density_gap_filled` is the
analysis-ready resolved product.

The header records:

* density resolution method;
* 1 cm grid spacing when `depth_grid_averaging` is selected;
* HS used for resolution;
* measured coverage for the present profiles;
* per-profile derived bulk density and SWE;
* whether per-layer density fallback was required.

The table contains:

* **Top / Bottom**: resolved interval geometry. For depth-grid averaging these
  are contiguous grid cells compressed back into interval rows.
* **Profile A / B / Extra**: each profile's independently resolved density over
  that output interval.
* **Density (kg/m3)**: the overall resolved density used for bulk density, SWE,
  and the profile figure.
* **Source**: measured, overlap-resolved, gap-filled, or edge-extension
  provenance for the overall column.

A profile with no measurements anywhere is omitted because there is no value
from which to resolve it.

## Per-layer fallback

When no Section 05 interval densities exist, CryoPit builds the overall column
from Section 07 per-layer densities. The selected density resolution method is
still applied to any gaps or overlaps in those layer intervals. The CSV header
records that per-layer fallback was used, and the live rail labels the result
with `layer rho`.

Interval densities always take precedence over per-layer fallback when any
interval density measurements exist.

## Live rail parity

The live rail uses the selected density resolution method immediately while the
user edits the pit. Changing the method recalculates bulk density and SWE and,
if a profile preview is already on screen, triggers a profile re-render.

The backend density analysis remains authoritative for archive/export products.
Regression tests compare the browser rail against the same canonical cases so
the live display and archived science products do not drift apart.
