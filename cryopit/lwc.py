"""Liquid water content from permittivity, with the formula of the sensor §6
names (repository.LWC_INSTRUMENTS).

Each sensor has its own calibration, and the formulas disagree: for a
SnowEx23 reading at 238 kg/m3 and permittivity 1.452, the WISe formula below
gives 0.56 % water by volume and Denoth's (Annals of Glaciology 19, 1994)
gives dry snow. So a reading becomes LWC only with its own sensor's formula,
and a sensor without one here gets -9999.

The A2 Photonic WISe's user manual gives the formula the SnowEx user guides
use (SnowEx20 Grand Mesa and Time Series, SnowEx23):

    ε = 1 + 1.202 (D − W) + 0.983 (D − W)² + 21.3 W

ε the permittivity, D the snow density in g/cm3, W the liquid water as a
fraction of the volume. SnowEx solves it by starting at W = 0 and repeating
W = (ε − 1 − 1.202 Ds − 0.983 Ds²) / 21.3, with Ds = D − W, five times;
wise_lwc() does the same, so its values are SnowEx's. A result below zero is
dry snow and is written as 0, as SnowEx writes it.
"""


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


# How a reading from each of §6's sensors becomes LWC: the formula, and how
# the LWC file's header names it.
LWC_FORMULAS = {
    "A2 Photonic WISe": ("A2 Photonic WISe (SnowEx)", wise_lwc),
}
