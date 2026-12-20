"""Liquid water content from permittivity, with the formula of the sensor §6
names (repository.LWC_INSTRUMENTS).

Each sensor has its own calibration, and the formulas disagree: for a
SnowEx23 reading at 238 kg/m3 and permittivity 1.452, the WISe's formula
below gives 0.56 % water by volume, and the SnowPro-40's dry snow. So a
reading becomes LWC only with its own sensor's formula, and without a sensor
it is -9999.

The A2 Photonic WISe's user manual gives the formula the SnowEx user guides
use (SnowEx20 Grand Mesa and Time Series, SnowEx23):

    ε = 1 + 1.202 (D − W) + 0.983 (D − W)² + 21.3 W

ε the permittivity, D the snow density in g/cm3, W the liquid water as a
fraction of the volume. SnowEx solves it by starting at W = 0 and repeating
W = (ε − 1 − 1.202 Ds − 0.983 Ds²) / 21.3, with Ds = D − W, five times;
wise_lwc() does the same, so its values are SnowEx's. A result below zero is
dry snow and is written as 0, as SnowEx writes it.

The SLF SnowPro's user manual (FPGA Company with SLF, version 3.01,
2026-12-02, p. 5) gives two:

- SnowPro-40 and -30, built like A. Denoth's own probes: his 1989 relation,

      ε = 1 + 1.92 ρ + 0.44 ρ² + 0.206 W + 0.0046 W²

  ρ the dry snow density in g/cm3 and W in % by volume, solved for W
  (Eq. 2). SLF's ISSW 2023 paper prints 0.187 and 0.0045 for the same
  relation, which give 7 to 10 % more water; CryoPit follows the manual.
- SnowPro-17, laid on the snow surface: SLF's own fit,

      ρ = −59.938 x² + 586.514 x    (kg/m3, Eq. 3)
      W = 0.271 Δε³ − 2.688 Δε² + 10.337 Δε    (Eq. 4)

  x the permittivity above air's (Eq. 3 writes ε, but its chart's axis is
  ε_snow − ε_air, and only that puts air at 0 kg/m3), Δε the permittivity
  above that of the same snow dry.

Both need the dry density. The row's Avg Density is the cutter's, water
included, so, as the manual suggests (p. 7) and as for the WISe, the water
found is taken back out of it and W worked out again, five times; a result
below zero is dry snow, written as 0. The sensor also shows LWC itself, from
a relation stored in it and the density typed into it, so its screen can
differ from the file.
"""
import math


def wise_lwc(permittivity, density):
    """Liquid water content in % by volume from a WISe permittivity and the
    layer's density in kg/m3; None when either is missing."""
    if permittivity is None or density is None:
        return None
    d, w = density / 1000, 0.0
    for _ in range(5):
        ds = d - w
        w = (permittivity - 1 - 1.202 * ds - 0.983 * ds * ds) / 21.3
    return max(0.0, 100 * w)


def _dry(density, w):
    """The dry snow density in kg/m3: the cutter's less the water found, if
    any (1 % of the volume as water weighs 10 kg/m3)."""
    return density - 10 * max(0.0, w)


def snowpro_lwc(permittivity, density):
    """Liquid water content in % by volume from an SLF SnowPro-40 or -30
    permittivity and the layer's density in kg/m3 (manual Eq. 2); None when
    either is missing."""
    if permittivity is None or density is None:
        return None
    w = 0.0
    for _ in range(5):
        rho = _dry(density, w) / 1000
        c = 1 + 1.92 * rho + 0.44 * rho * rho - permittivity
        w = (-0.206 + math.sqrt(max(0.0, 0.206 ** 2 - 4 * 0.0046 * c))) / (2 * 0.0046)
    return max(0.0, w)


def snowpro17_lwc(permittivity, density):
    """Liquid water content in % by volume from an SLF SnowPro-17 permittivity
    and the layer's density in kg/m3 (manual Eq. 3 and 4); None when either is
    missing."""
    if permittivity is None or density is None:
        return None
    w = 0.0
    for _ in range(5):
        rho = _dry(density, w)
        x = (586.514 - math.sqrt(max(0.0, 586.514 ** 2 - 4 * 59.938 * rho))) / (2 * 59.938)
        d = permittivity - (1 + x)
        w = 0.271 * d ** 3 - 2.688 * d ** 2 + 10.337 * d
    return max(0.0, w)


# How a reading from each of §6's sensors becomes LWC: the formula, and how
# the LWC file's header names it.
LWC_FORMULAS = {
    "SLF SnowPro-40": ("SLF SnowPro manual 3.01, Eq. 2 (Denoth 1989)", snowpro_lwc),
    "SLF SnowPro-30": ("SLF SnowPro manual 3.01, Eq. 2 (Denoth 1989)", snowpro_lwc),
    "SLF SnowPro-17": ("SLF SnowPro manual 3.01, Eq. 3 and 4 (SnowPro-17)", snowpro17_lwc),
    "A2 Photonic WISe": ("A2 Photonic WISe (SnowEx)", wise_lwc),
}
