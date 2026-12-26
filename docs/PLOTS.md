# The profile figure

CryoPit draws the snow profile as you fill in the pit, and saves it with the pit
as a PNG (a picture) and a PDF (sharp at any size, so best for papers).

## How to read it

The height is on the side: the surface at the top, the ground at 0.

**Left: the layers.** The longer the bar, the harder the layer (fist, F, is the
shortest; ice, I, the longest). The color and symbol give the grain type. The
narrow strip beside the bars shows how wet each layer was. A layer with no
hardness recorded is a grey dashed outline, and grey in the strip means that no
wetness was recorded.

**Right: density and temperature.** The bars are density. The line is
temperature, with its scale along the top and a dotted line at 0 °C. A faint
band, in the color of the wetness, crosses this side wherever a layer is moist
or wetter.

Every layer has its true thickness. In a pit with many thin layers, the labels
are moved apart, with a line from each to its layer, and the page grows taller.
With more than about 115 layers the labels get small: zoom in on the PDF.

Press the figure to see it full screen, and press again to look closer.

You can leave out what you did not measure. The figure needs only temperature,
density or layers. Liquid water content is not drawn. The title is the pit,
location and date; change it or turn it off in Profile.

## Density bars

| Looks like | Means |
|---|---|
| White with diagonal lines | Measured. The thin line at its end shows how far the profiles differ. |
| Grey with a dashed edge | Worked out, where nothing was measured or cuts overlap |

How it is worked out: [DENSITY.md](DENSITY.md).

## Grain type colors

These are the official colors of the international snow classification (Fierz
et al., 2009). A subtype such as `FCxr` has the color of its class.

| Class | Color code | | Class | Color code |
|---|---|---|---|---|
| PP | `#00FF00` | | DH | `#0000FF` |
| MM | `#FFD700` | | SH | `#FA00FF` |
| DF | `#228B22` | | MF | `#FF0000` |
| RG | `#FFB6C1` | | IF | `#00FFFF` |
| FC | `#ADD8E6` | | | |

A melt-freeze crust, `MFcr`, is white with vertical stripes. The symbols follow
the same classification. A few subtypes share their class's symbol, so the code
is always printed beside it.

## Wetness colors

The classification sets no colors for wetness. These are CryoPit's own:

| | | Color code |
|---|---|---|
| D | Dry | `#ffffff` |
| M | Moist | `#4fc3f7` |
| W | Wet | `#1565c0` |
| V | Very wet | `#5e35b1` |
| S | Slush | `#37474f` |

Where a layer is too thin for its letter, the letter is beside the grain code
instead: `IF (D)`.

## Size

The page starts at 9 × 7.2 inches and grows with the number of layers, up to
12 × 24. The PNG has 150 dots per inch; for more, set `CRYOPIT_FIGURE_DPI`
([CONFIGURATION.md](CONFIGURATION.md)).
