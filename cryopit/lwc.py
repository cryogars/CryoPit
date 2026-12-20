"""Liquid water content from permittivity, with the formula of the sensor §6
names (repository.LWC_INSTRUMENTS). docs/LWC.md gives each formula, its
source, and how the water is taken out of the cutter's density.

A reading becomes LWC only with its own sensor's formula, for they disagree:
SnowEx23's 1.452 at 238 kg/m3 is 0.56 % water for the WISe, dry snow for
the SnowPro-40.

static/js/22_lwc.js repeats these, operation for operation, to show the
values in §6 as they are typed; tests/test_lwc_live.mjs holds the two to
the same digits. Keep them in step.
"""
import math


def wise_lwc(permittivity, density):
    """Liquid water content in % by volume from a WISe permittivity and the
    layer's density in kg/m3, solved in SnowEx's five steps, so its values
    are SnowEx's; None when either is missing."""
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
        w = (-0.206 + math.sqrt(max(0.0, 0.206 * 0.206 - 4 * 0.0046 * c))) / (2 * 0.0046)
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
        # Eq. 3 is in the dry snow's ε − 1, the axis of the manual's chart
        x = (586.514 - math.sqrt(max(0.0, 586.514 * 586.514 - 4 * 59.938 * rho))) / (2 * 59.938)
        d = permittivity - (1 + x)
        w = 0.271 * (d * d * d) - 2.688 * (d * d) + 10.337 * d
    return max(0.0, w)


# The most water a reading can show, in % by volume. The SnowPro manual 3.01
# gives each SnowPro a "Snow moisture range 0..20 vol. %" (p. 4); no source
# gives the WISe's yet, so it is held to the same. A value beyond is no
# measurement (the -17's formula runs past 100 % there), so §6 shows "> 20 %"
# and the LWC file -9999.
SENSOR_RANGE = 20.0

# How a reading from each of §6's sensors becomes LWC: how the LWC file's
# header names the formula, the formula, and the sensor's range.
LWC_FORMULAS = {
    "SLF SnowPro-40": ("SLF SnowPro manual 3.01, Eq. 2 (Denoth 1989)", snowpro_lwc, SENSOR_RANGE),
    "SLF SnowPro-30": ("SLF SnowPro manual 3.01, Eq. 2 (Denoth 1989)", snowpro_lwc, SENSOR_RANGE),
    "SLF SnowPro-17": ("SLF SnowPro manual 3.01, Eq. 3 and 4 (SnowPro-17)", snowpro17_lwc,
                       SENSOR_RANGE),
    "A2 Photonic WISe": ("A2 Photonic WISe (SnowEx)", wise_lwc, SENSOR_RANGE),
}


def lwc_value(sensor, permittivity, density):
    """The LWC file's value for one reading: % by volume to one decimal, or
    None when there is no sensor, reading or density, or when the value is
    beyond the sensor's range."""
    _, formula, most = LWC_FORMULAS.get(sensor or "", (None, None, None))
    w = formula(permittivity, density) if formula else None
    w = None if w is None else round(w, 1)
    return None if w is None or w > most else w
