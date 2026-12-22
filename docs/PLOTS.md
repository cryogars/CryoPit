# The CryoPit profile figure

The reference figure rendered by `cryopit/plot.py` is shown in §10 and written
into the pit archive as a PNG, with a vector PDF when PDF serialization
succeeds. Downloads also include the generated profile products when rendering
succeeds. This document is the authoritative description of the figure's
conventions, including CryoPit-specific display choices.

## Anatomy

The figure uses two panels sharing the height axis (surface at top, ground at
0). The axis runs from just below the ground to just above the surface, and
stretches to include every temperature reading and layer, so soil readings
(down to −10 cm), and readings and layers above an uneven surface (up to 10 cm
over total depth), are always drawn. Layers are drawn where they were recorded;
the density column stops at the total depth, as SWE does:

* **Left - stratigraphy**: hand-hardness bars growing leftward on the
  quadratic scale F=1, 4F=2, 1F=5, P=10, K=17, I=26 (axis spans only the
  hardnesses present, plus annotation space); grain-type fill and symbols;
  the wetness strip at the panel's inner edge. A layer with no hardness
  recorded is a grey dashed outline across the bars' width, unfilled, and the
  key says "Hardness not recorded": it is not drawn as F, the softest class.
* **Temperature axis**: spans every reading, 0 °C always in view, so a soil
  reading below the ground or a warm reading is never cut off.
* **Right - density + temperature**: the gap-filled density column as
  horizontal bars, with the temperature curve on a secondary top axis
  (dotted 0 °C reference; axis bounds are isothermal-safe).

Temperature and density can be plotted before any complete stratigraphy layers
exist. In that state the figure is generated without stratigraphy. If there is
no plottable temperature, density, or complete stratigraphy data, the browser
shows an instructional empty state instead of requesting a profile render.
LWC is archived/exported but is not part of this figure.

The automatic title is `pit · location · date`. The Figure-title control in §10
can replace it or suppress the title entirely.

## Grain types (official ICSSG)

Layer fill uses the official ICSSG main-class colors (Fierz et al., 2009);
subtypes inherit their main class via the two-letter prefix:

| Class | Hex | | Class | Hex |
|---|---|---|---|---|
| PP | `#00FF00` | | DH | `#0000FF` |
| MM | `#FFD700` | | SH | `#FA00FF` |
| DF | `#228B22` | | MF | `#FF0000` |
| RG | `#FFB6C1` | | IF | `#00FFFF` |
| FC | `#ADD8E6` | | | |

**MFcr** is special-cased: white fill with vertical striping and a black edge,
so a melt-freeze crust can never disappear white-on-white.

Grain symbols follow the classification's figures (Fierz et al., 2009,
Appendix A.1): one for each of the 46 codes, the nine classes and their 37
subclasses. Seven subclasses share their class's symbol, as the classification
draws them: `MMrp`, `DFdc`, `RGlr`, `FCso`, `DHcp`, `SHsu` and `IFil`. CryoPit
draws the symbols itself, as vector paths in a 16 pt square
(`cryopit/grains.py`), so they stay sharp in the PDF, and the lane is sized
from that square. The form's grain picker shows the same drawings. The code
printed beside every symbol keeps each layer unambiguous, the shared symbols
included. Codes for layers thinner than 3 cm carry the wetness letter too:
`IF (D)`.

## Wetness (CryoPit's own scale)

The ICSSG defines the classes D/M/W/V/S but assigns **no colors** - the
following scale is CryoPit's convention:

| Class | | Hex |
|---|---|---|
| D | Dry | `#ffffff` (white - "color means water") |
| M | Moist | `#4fc3f7` |
| W | Wet | `#1565c0` |
| V | Very wet | `#5e35b1` |
| S | Slush | `#37474f` |

Dry is deliberately **white**, so the whole system reads as one rule: color
means water - in the strip just as in the guides (dry layers cast no band).
Grey in the strip means wetness was not recorded. The strip is detached beside
the stratigraphy bars. Its letter is inscribed when the layer is at least 3 cm
thick; thinner layers carry the wetness letter in their annotation code instead.
The wetness legend lists only classes present in the pit.

**Wetness guides**: layers Moist and wetter also cast a faint band
(alpha 0.13) across the density/temperature panel at their exact extent, so the
wetness ↔ temperature relationship reads at a glance. The density axis keeps
12% headroom past the longest bar + whisker, guaranteeing the band stays
visible beside even a near-ice-density bar. Dry pits render with no guides.
Legend entry: "Moist+ layer", present only when guides are.

## Density styling (provenance vocabulary)

The panel draws the resolved density column from `cryopit/density.py`. The
selected method is documented in [DENSITY.md](DENSITY.md); the figure uses the
`Source` provenance to distinguish directly measured density from density that
was resolved across an overlap or missing depth.

| Style | Meaning | Source in `density_gap_filled` |
|---|---|---|
| White, hatched `/`, black edge, whisker | Directly measured density | `A measured`, `A+B measured, clipped` |
| Hatched measured stretch plus grey dashed extension | Exact-interval edge extension | `A measured, extended to HS` (or `to 0`) |
| Grey, dashed edge, no hatch | Derived density from a gap, depth-grid nearest neighbor, or overlap average | `gap-filled (neighbor-mean)`, `gap-filled (nearest-neighbor)`, `overlap-averaged` |

An overlap-averaged segment (depth-grid averaging) is intentionally rendered
as derived rather than directly measured, and compressed grid regions retain their measured/overlap/gap provenance instead of being
made to look like one continuous measured interval.

## Figure size and output

The profile is **adaptive rather than fixed-size**. The base canvas is 9 × 7.2
inches. It grows with layer count, annotation-symbol height, and the thinnest
colored stratigraphy layers, up to 12 × 16 inches. This gives crowded profiles
more annotation room and preserves useful vertical resolution without changing
any measured layer boundary. A 16-inch page holds about 50 labels at full size.
With more layers than that the symbols and codes shrink to fit, so they never
overlap; from about 70 layers the page grows instead, to 24 inches at most, to
keep codes at 6.5 pt. Past about 115 layers they shrink further, and the PDF is
the copy to read.

The archived PNG uses `CRYOPIT_FIGURE_DPI` (150 DPI by default; supported range
72–300). The on-screen preview remains fixed at 150 DPI. Because the canvas is
adaptive and the image is saved with a tight bounding box, there is no single
fixed PNG pixel dimension. The companion PDF is vector and should be preferred
when arbitrary publication scaling is needed.

## Small-print rules

* **True layer thickness**: stratigraphy bars are drawn at their measured top
  and bottom depths. CryoPit does not inflate thin layers to a minimum display
  thickness.
* **Thin colored layers**: the figure can grow vertically to preserve usable
  resolution. Where a very thin colored bar would otherwise be consumed by
  its fixed-width black boundary stroke, the boundary stroke is tapered rather
  than changing the bar height. Pale/white layers such as MFcr keep their full
  outline because the outline is necessary for visibility.
* **Annotation declutter**: symbol+code annotations for tightly packed layers
  are nudged apart vertically while preserving surface-to-ground order and
  staying inside the panel. A leader line runs level with its layer's true
  midpoint until it is past the hardest bar, then slants to its label, so it
  crosses no bar and no other leader.
* **Legends** live in the footer and only show what the pit contains.
