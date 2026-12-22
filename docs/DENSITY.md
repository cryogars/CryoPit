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
* **HS**: total snow depth. Everything is counted from it down. A top may sit
  up to 10 cm above it, since the surface along a pit wall is rarely flat (the
  form warns), and that part is cut off before anything is resolved: bulk
  density, SWE and coverage describe the pit's recorded depth. With interval
  precedence the shortened interval's Source reads `A measured, clipped`; an interval
  wholly above the surface drops out. The stored rows keep what was recorded.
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
to the `density_gap_filled` CSV's header. The form starts on `interval_precedence`; a pit
always names its method, and the server refuses one that does not.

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

The CSV's `Source` column names the profiles measured on a row, then what
resolution did to it. Typical values:

* `A+B measured`
* `A+B measured, clipped`, the part of an interval the one above it left
* `gap-filled (neighbor-mean)`
* `A+B measured, extended to HS`
* `A+B measured, extended to 0`
* `A measured, extended to HS and 0`, for a single interval stretched both ways
* `A+B measured, clipped, extended to 0`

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

Typical `Source` values:

* `A+B measured`
* `A+B+Extra measured, overlap-averaged`
* `gap-filled (nearest-neighbor)`
* `gap-filled (nearest-neighbor to HS)`
* `gap-filled (nearest-neighbor to 0)`

The CSV header records both `depth_grid_averaging` and the 1 cm grid spacing.

## Example showing the two methods

For HS = 100 cm and these profile A measurements:

| Top | Bottom | Density |
|---:|---:|---:|
| 100 | 70 | 200 |
| 80 | 50 | 300 |
| 40 | 20 | 400 |

there is a 10 cm overlap from 80-70 cm and a 10 cm gap from 50-40 cm.

**Interval precedence** resolves:

| Top | Bottom | Density | Source |
|---:|---:|---:|---|
| 100 | 70 | 200 | A measured |
| 70 | 50 | 300 | A measured, clipped |
| 50 | 40 | 350 | gap-filled (neighbor-mean) |
| 40 | 0 | 400 | A measured, extended to 0 |

Bulk density = **315 kg/m3** and SWE = **315 mm**.

**Depth-grid averaging** resolves, after contiguous cells are compressed:

| Top | Bottom | Density | Source |
|---:|---:|---:|---|
| 100 | 80 | 200 | A measured |
| 80 | 70 | 250 | A measured, overlap-averaged |
| 70 | 50 | 300 | A measured |
| 50 | 45 | 300 | gap-filled (nearest-neighbor) |
| 45 | 40 | 400 | gap-filled (nearest-neighbor) |
| 40 | 20 | 400 | A measured |
| 20 | 0 | 400 | gap-filled (nearest-neighbor to 0) |

Bulk density = **320 kg/m3** and SWE = **320 mm**.

## Derived bulk density and SWE

For every method, CryoPit derives values from the method's fully resolved
column:

    bulk = sum(rho * thickness) / sum(thickness)
    SWE [mm] = sum(rho * thickness_cm) / 100

The overall values appear in the `density_gap_filled` CSV header, the live
rail, and the profile figure.

Each measured profile A, B, and Extra is also resolved independently with the
same selected method, from its own readings alone: another profile's interval
decides the pit's column, never this profile's. Its own `bulk_X`, `SWE_X`, and
measured coverage are written to the gap-filled density CSV. A wholly absent
profile is omitted.

Measured coverage is the exact union of depths carrying original measurements,
so overlapping measurements are never double-counted as extra coverage.

## The `density_gap_filled` CSV

The raw `density` CSV is the measurement record. `density_gap_filled` is the
analysis-ready resolved product, and the only file with values derived from
the density profile.

The header records:

* density resolution method;
* 1 cm grid spacing when `depth_grid_averaging` is selected;
* the CryoPit version that derived it (`# Derived By`);
* HS used for resolution;
* the pit's derived bulk density and SWE;
* whether per-layer density fallback was required;
* for each profile measured, its coverage, bulk density and SWE.

The table contains:

* **Top / Bottom**: resolved interval geometry. For depth-grid averaging these
  are contiguous grid cells compressed back into interval rows.
* **Density Profile A / Density Profile B / Extra Density**, named as in the
  density CSV: each profile's independently resolved density over that output
  interval.
* **Density (kg/m3)**: the overall resolved density used for bulk density, SWE,
  and the profile figure.
* **Source**: how each row of the overall column came about, in the words
  listed under each method above.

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
