"""Liquid water content from permittivity.

Each sensor has its own calibration, and the formulas disagree: for a
SnowEx23 reading at 238 kg/m3 and permittivity 1.452, the WISe formula below
gives 0.56 % water by volume and Denoth's (Annals of Glaciology 19, 1994)
gives dry snow. So LWC is worked out only for a sensor whose formula is
known, and a number is never written from another sensor's calibration.

The A2 Photonic WISe's user manual gives the formula the SnowEx user guides
use (SnowEx20 Grand Mesa and Time Series, SnowEx23):

    ε = 1 + 1.202 (D − W) + 0.983 (D − W)² + 21.3 W

ε the permittivity, D the snow density in g/cm3, W the liquid water as a
fraction of the volume. SnowEx solves it by starting at W = 0 and repeating
W = (ε − 1 − 1.202 Ds − 0.983 Ds²) / 21.3, with Ds = D − W, five times;
wise_lwc() does the same, so its values are SnowEx's. A result below zero is
dry snow and is written as 0, as SnowEx writes it.
"""
import re

_WISE = re.compile(r"\bwise\b", re.IGNORECASE)


def names_wise(device):
    """True when the device named in §6 (Model) is a WISe."""
    return bool(device) and bool(_WISE.search(device))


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
