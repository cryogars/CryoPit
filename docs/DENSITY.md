# Density and SWE

How CryoPit turns your density cuts into one density for every depth, and from
that the bulk density and the snow water equivalent (SWE).

What you measured is never changed. It stays in the `density` file. What
CryoPit works out goes in a second file, `density_gap_filled`, which says how
each row came about.

## The steps

1. **Average each cut.** If you measured profiles A and B on an interval, its
   density is their mean. A profile you did not measure is not counted.
2. **Settle overlaps and gaps**, by the method you choose in Density (below).
3. **Add it up.** Thicker layers count for more:

       bulk density = sum(density × thickness) / sum(thickness)
       SWE in mm    = sum(density × thickness in cm) / 100

Everything is counted from the total depth down. If a cut starts a few
centimeters above it, that part is left out. If you did not enter a total depth, the
top of the highest cut or layer takes its place. Densities must be 1–917 kg/m³.

If Density is empty, CryoPit uses the layer densities from Stratigraphy instead,
and the file says so.

## The two methods

**Interval precedence** (the one a new pit starts with)

- Where two cuts overlap, the upper one counts.
- A gap takes the mean of the cuts just above and below it.
- A gap at the surface or the ground takes the nearest cut's density.

**Depth-grid averaging**

- The snow is split into 1 cm steps, and at the edges of every cut, so thin
  layers keep their true thickness.
- Where cuts overlap, their mean counts.
- A gap takes the nearest cut's density, so it splits halfway between the two.

The method is saved with the pit and named at the top of the file.

## An example

100 cm of snow, with cuts at 100–70 cm (200 kg/m³), 80–50 cm (300) and
40–20 cm (400). The first two overlap from 80 to 70 cm, and nothing was
measured from 50 to 40 cm or below 20 cm.

**Interval precedence** gives 315 kg/m³ and 315 mm of SWE:

| Top | Bottom | Density | Source |
|---:|---:|---:|---|
| 100 | 70 | 200 | A measured |
| 70 | 50 | 300 | A measured, clipped |
| 50 | 40 | 350 | gap-filled (neighbor-mean) |
| 40 | 0 | 400 | A measured, extended to 0 |

**Depth-grid averaging** gives 320 kg/m³ and 320 mm of SWE:

| Top | Bottom | Density | Source |
|---:|---:|---:|---|
| 100 | 80 | 200 | A measured |
| 80 | 70 | 250 | A measured, overlap-averaged |
| 70 | 50 | 300 | A measured |
| 50 | 45 | 300 | gap-filled (nearest-neighbor) |
| 45 | 40 | 400 | gap-filled (nearest-neighbor) |
| 40 | 20 | 400 | A measured |
| 20 | 0 | 400 | gap-filled (nearest-neighbor to 0) |

## What the Source column says

| Words | Meaning |
|---|---|
| `A measured`, `A+B measured` | Which profiles were measured there |
| `clipped` | Shortened, because the cut above it overlaps |
| `extended to HS`, `extended to 0` | Stretched to the surface (HS is the total depth) or to the ground |
| `overlap-averaged` | The mean of cuts that overlap |
| `gap-filled (neighbor-mean)` | Not measured: the mean of the cuts above and below |
| `gap-filled (nearest-neighbor)` | Not measured: the nearest cut |

## The rest of the file

- The top lists the method, the depth it counted from, the bulk density and SWE, the
  CryoPit version, and for each profile how much of the snow it covered and its
  own bulk density and SWE.
- Each profile you measured has its own column, worked out from that profile
  alone. A profile you never measured has none.

The panel at the right of the form shows the same numbers as you type.
