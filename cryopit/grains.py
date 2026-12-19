"""ICSSG grain shapes: the nine classes, their 37 subclasses, and the symbol
each one is drawn with.

Fierz et al. (2009), The International Classification for Seasonal Snow on the
Ground, UNESCO-IHP, Appendix A.1. The form lists the codes grouped by class
(GRAINS in static/js/00_core.js, kept identical by the tests), the server
accepts exactly these codes (repository.GRAIN_TYPES), and the profile figure
(plot.py) and the form's grain picker (web.py) draw each symbol from SYMBOLS.

A symbol is drawn in a 2 x 2 box centred on the origin, y up: strokes STROKE
wide with square-cut ends and mitred corners, and filled shapes. The shapes
follow the classification's figures; the drawing is CryoPit's own.
"""
import math

CLASSES = (
    ("PP", "Precipitation particles", (
        ("PPco", "Columns"),
        ("PPnd", "Needles"),
        ("PPpl", "Plates"),
        ("PPsd", "Stellars, dendrites"),
        ("PPir", "Irregular crystals"),
        ("PPgp", "Graupel"),
        ("PPhl", "Hail"),
        ("PPip", "Ice pellets"),
        ("PPrm", "Rime"))),
    ("MM", "Machine made snow", (
        ("MMrp", "Round polycrystalline particles"),
        ("MMci", "Crushed ice particles"))),
    ("DF", "Decomposing and fragmented precipitation particles", (
        ("DFdc", "Partly decomposed precipitation particles"),
        ("DFbk", "Wind-broken precipitation particles"))),
    ("RG", "Rounded grains", (
        ("RGsr", "Small rounded particles"),
        ("RGlr", "Large rounded particles"),
        ("RGwp", "Wind packed"),
        ("RGxf", "Faceted rounded particles"))),
    ("FC", "Faceted crystals", (
        ("FCso", "Solid faceted particles"),
        ("FCsf", "Near surface faceted particles"),
        ("FCxr", "Rounding faceted particles"))),
    ("DH", "Depth hoar", (
        ("DHcp", "Hollow cups"),
        ("DHpr", "Hollow prisms"),
        ("DHch", "Chains of depth hoar"),
        ("DHla", "Large striated crystals"),
        ("DHxr", "Rounding depth hoar"))),
    ("SH", "Surface hoar", (
        ("SHsu", "Surface hoar crystals"),
        ("SHcv", "Cavity or crevasse hoar"),
        ("SHxr", "Rounding surface hoar"))),
    ("MF", "Melt forms", (
        ("MFcl", "Clustered rounded grains"),
        ("MFpc", "Rounded polycrystals"),
        ("MFsl", "Slush"),
        ("MFcr", "Melt-freeze crust"))),
    ("IF", "Ice formations", (
        ("IFil", "Ice layer"),
        ("IFic", "Ice column"),
        ("IFbi", "Basal ice"),
        ("IFrc", "Rain crust"),
        ("IFsc", "Sun crust, firnspiegel"))),
)

GRAIN_TYPES = tuple(code for cls, _, subs in CLASSES for code in (cls, *(s for s, _ in subs)))
NAMES = {code: name for cls, cname, subs in CLASSES for code, name in ((cls, cname), *subs)}

STROKE = 0.24   # 12 % of the symbol's size: the classification's weight


# --- path building ------------------------------------------------------------
# A shape is (kind, ops, width): kind "stroke" or "fill", ops a list of
# ("M", x, y), ("L", x, y), ("C", x1, y1, x2, y2, x, y) and ("Z",). Circles and
# arcs become cubic Beziers, which SVG and matplotlib both draw exactly.

def _line(*pts):
    return [("M", *pts[0])] + [("L", *p) for p in pts[1:]]


def _closed(*pts):
    return _line(*pts) + [("Z",)]


def _rect(x0, y0, x1, y1, ccw=True):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return _closed(*(pts if ccw else pts[::-1]))


def _arc(cx, cy, r, a0, a1, move=True):
    """From a0 to a1 degrees (a1 < a0 runs clockwise), at most 90 deg a curve."""
    a0, a1 = math.radians(a0), math.radians(a1)
    n = max(1, math.ceil(abs(a1 - a0) / (math.pi / 2) - 1e-9))
    step = (a1 - a0) / n
    k = 4 / 3 * math.tan(step / 4)
    ops = [("M", cx + r * math.cos(a0), cy + r * math.sin(a0))] if move else []
    for i in range(n):
        a, b = a0 + i * step, a0 + (i + 1) * step
        ops.append(("C",
                    cx + r * (math.cos(a) - k * math.sin(a)), cy + r * (math.sin(a) + k * math.cos(a)),
                    cx + r * (math.cos(b) + k * math.sin(b)), cy + r * (math.sin(b) - k * math.cos(b)),
                    cx + r * math.cos(b), cy + r * math.sin(b)))
    return ops


def _circle(cx, cy, r, ccw=True):
    return _arc(cx, cy, r, 0, 360 if ccw else -360) + [("Z",)]


def _union_outline(centres, r):
    """The outline, counter-clockwise, of equal overlapping circles listed
    counter-clockwise around their middle: each contributes its outer arc."""
    n = len(centres)
    meets = []
    for i in range(n):
        (ax, ay), (bx, by) = centres[i], centres[(i + 1) % n]
        d = math.hypot(bx - ax, by - ay)
        h = math.sqrt(r * r - d * d / 4)
        ux, uy = (bx - ax) / d, (by - ay) / d
        meets.append(((ax + bx) / 2 + h * uy, (ay + by) / 2 - h * ux))
    ops = []
    for i, (cx, cy) in enumerate(centres):
        (px, py), (qx, qy) = meets[i - 1], meets[i]
        a0 = math.degrees(math.atan2(py - cy, px - cx))
        a1 = math.degrees(math.atan2(qy - cy, qx - cx))
        while a1 <= a0:
            a1 += 360
        ops += _arc(cx, cy, r, a0, a1, move=not ops)
    return ops + [("Z",)]


def _stroke(ops, width=STROKE):
    return ("stroke", ops, width)


def _fill(*ops_lists):
    return ("fill", [op for ops in ops_lists for op in ops], 0)


def _triangle_centres(d):
    """Two circles above, one below, d apart, the group centred: listed
    counter-clockwise."""
    h = d * math.sqrt(3) / 2
    return [(0.0, -h / 2), (d / 2, h / 2), (-d / 2, h / 2)]


# --- the symbols --------------------------------------------------------------

def _rounded_chevron(s):
    # a chevron whose point is rounded off: DHxr (s=1, up) and SHxr (s=-1)
    return [_stroke([("M", -0.86, -0.6 * s), ("L", -0.36, 0.22 * s),
                     ("C", -0.2, 0.5 * s, -0.12, 0.6 * s, 0, 0.6 * s),
                     ("C", 0.12, 0.6 * s, 0.2, 0.5 * s, 0.36, 0.22 * s),
                     ("L", 0.86, -0.6 * s)])]


_MFCL = _triangle_centres(0.76)
_MFPC = _triangle_centres(0.86)   # lobes that just meet: deep notches, the middle filled
_MFSL = _triangle_centres(1.04)
_RGXF_CY = -0.18

SYMBOLS = {
    # Precipitation particles
    "PP": [_stroke(_line((-0.85, 0), (0.85, 0))), _stroke(_line((0, -0.85), (0, 0.85)))],
    "PPco": [_stroke(_rect(-0.8, -0.42, 0.8, 0.42))],
    "PPnd": [_stroke(_line((-0.86, 0), (0.86, 0))),
             _stroke(_line((-0.42, 0.4), (-0.8, 0), (-0.42, -0.4))),
             _stroke(_line((0.42, 0.4), (0.8, 0), (0.42, -0.4)))],
    "PPpl": [_stroke(_closed(*[(0.8 * math.cos(math.radians(a)), 0.8 * math.sin(math.radians(a)))
                               for a in range(0, 360, 60)])),
             _fill(_circle(0, 0, 0.2))],
    "PPsd": [_stroke(_line((0, -0.86), (0, 0.86))),
             _stroke(_line((-0.745, -0.43), (0.745, 0.43))),
             _stroke(_line((-0.745, 0.43), (0.745, -0.43)))],
    "PPir": [_stroke([("M", -0.84, -0.86), ("L", -0.5, 0.02),
                      ("C", -0.3, 0.56, -0.08, 0.84, 0.2, 0.84),
                      ("C", 0.45, 0.84, 0.66, 0.6, 0.84, 0.3)]),
             _stroke(_line((-0.51, 0.0), (0.18, 0.0)))],
    "PPgp": [_stroke(_line((0.24, 0.84), (-0.66, -0.76), (0.66, -0.76), (-0.24, 0.84))),
             _stroke(_line((-0.62, 0.28), (0.62, 0.28)))],
    "PPhl": [_fill(_closed((-0.88, -0.76), (0.88, -0.76), (0, 0.76)))],
    "PPip": [_stroke(_closed((-0.68, -0.6), (0.68, -0.6), (0, 0.58))),
             _fill(_circle(0, -0.2, 0.17))],
    "PPrm": [_stroke(_line((-0.62, 0.86), (0, -0.66), (0.62, 0.86))),
             _stroke(_line((-0.48, 0.52 - 0.18), (0.48, 0.52 - 0.18)))],
    # Machine made snow
    "MM": [_stroke(_circle(0, 0, 0.78)), _stroke(_circle(0, 0, 0.34))],
    "MMci": [_stroke(_line((-0.84, -0.78), (0.84, 0.68))),
             _stroke(_arc(0.0, -0.05, 0.68, -139.0, 41.0)),
             _stroke(_arc(0.0, -0.05, 0.3, -139.0, 41.0))],
    # Decomposing and fragmented precipitation particles
    "DF": [_stroke(_line((-0.74, -0.74), (0.74, 0.74)))],
    "DFbk": [_stroke(_line((-0.8, -0.8), (-0.13, -0.13))), _stroke(_line((0.13, 0.13), (0.8, 0.8)))],
    # Rounded grains
    "RG": [_fill(_circle(0, 0, 0.62))],
    "RGsr": [_fill(_circle(0, 0, 0.3))],
    "RGwp": [_fill(_circle(0, 0, 0.54)), _stroke(_line((-0.86, -0.72), (0.86, 0.72)))],
    "RGxf": [_stroke([("M", 0.6, 0.76), ("L", -0.6, 0.76), ("L", -0.6, _RGXF_CY)]
                     + _arc(0, _RGXF_CY, 0.6, 180, 360, move=False) + [("Z",)]),
             _fill(_circle(0, _RGXF_CY, 0.5))],
    # Faceted crystals
    "FC": [_stroke(_rect(-0.66, -0.66, 0.66, 0.66))],
    "FCsf": [_stroke(_rect(-0.66, -0.66, 0.66, 0.66)), _stroke(_line((-0.66, -0.66), (0.66, 0.66)))],
    "FCxr": [_stroke([("M", -0.6, -0.8), ("L", 0.6, -0.8), ("L", 0.6, 0.16)]
                     + _arc(0, 0.16, 0.6, 0, 180, move=False) + [("Z",)]),
             _stroke(_line((-0.6, 0.04), (0.6, 0.04)))],
    # Depth hoar
    "DH": [_stroke(_line((-0.8, -0.78), (0, 0.66), (0.8, -0.78)))],
    "DHpr": [_stroke(_line((-0.76, -0.56), (-0.76, 0.48), (0.76, 0.48), (0.76, -0.56)))],
    "DHch": [_stroke(_line((-0.8, -0.78), (0, 0.66), (0.8, -0.78))),
             _stroke(_line((-0.1, -0.78), (0.35, 0.03)))],
    "DHla": [_stroke(_line((-0.84, -0.72), (-0.42, 0.66), (0.42, 0.66), (0.84, -0.72))),
             _stroke(_line((-0.65, -0.1), (0.65, -0.1)))],
    "DHxr": _rounded_chevron(1),
    # Surface hoar
    "SH": [_stroke(_line((-0.8, 0.78), (0, -0.66), (0.8, 0.78)))],
    "SHcv": [_stroke(_arc(0, -0.6, 1.4, 124.8, 55.2)),
             _stroke(_line((-0.56, 0.3), (0, -0.66), (0.56, 0.3)))],
    "SHxr": _rounded_chevron(-1),
    # Melt forms
    "MF": [_stroke(_circle(0, 0, 0.74))],
    "MFcl": [_stroke(_circle(x, y, 0.38)) for x, y in _MFCL],
    "MFpc": [_fill(_union_outline(_MFPC, 0.46),
                   *[_circle(x, y, 0.22, ccw=False) for x, y in _MFPC])],
    "MFsl": [_stroke(_circle(x, y, 0.25)) for x, y in _MFSL],
    "MFcr": [_stroke(_union_outline([(0.38, 0), (-0.38, 0)], 0.5), 0.15),
             _stroke(_circle(0.38, 0, 0.25), 0.15), _stroke(_circle(-0.38, 0, 0.25), 0.15)],
    # Ice formations
    "IF": [_fill(_rect(-0.82, -0.46, 0.82, 0.46))],
    "IFic": [_fill(_rect(-0.4, -0.84, 0.4, 0.84))],
    "IFbi": [_fill(_rect(-0.82, -0.48, 0.82, 0.48), _rect(-0.58, -0.14, 0.58, 0.14, ccw=False))],
    "IFrc": [_fill(_rect(-0.62, 0.13, 0.62, 0.37)), _fill(_rect(-0.62, -0.37, 0.62, -0.13))],
    "IFsc": [_fill(_rect(-0.56, -0.12, 0.56, 0.12))],
}
# Seven subclasses share their class's symbol, as in the classification.
for _code, _same_as in (("MMrp", "MM"), ("DFdc", "DF"), ("RGlr", "RG"), ("FCso", "FC"),
                        ("DHcp", "DH"), ("SHsu", "SH"), ("IFil", "IF")):
    SYMBOLS[_code] = SYMBOLS[_same_as]


def svg_path(ops):
    """SVG path data, y flipped: SVG runs y down."""
    out = []
    for op in ops:
        nums = [v if i % 2 == 0 else -v for i, v in enumerate(op[1:])]
        out.append(op[0] + " ".join(f"{v:.3f}".rstrip("0").rstrip(".") for v in nums))
    return "".join(out)


def svg_body(code):
    """The symbol as SVG elements in viewBox -1 -1 2 2, in currentColor."""
    parts = []
    for kind, ops, width in SYMBOLS[code]:
        if kind == "fill":
            parts.append(f'<path d="{svg_path(ops)}" fill="currentColor"/>')
        else:
            parts.append(f'<path d="{svg_path(ops)}" fill="none" stroke="currentColor" '
                         f'stroke-width="{width:g}" stroke-linecap="butt" stroke-linejoin="miter" '
                         f'stroke-miterlimit="4"/>')
    return "".join(parts)


def svg_sprite():
    """Every symbol as an SVG <symbol id="g-CODE">, for <use href="#g-CODE">."""
    return ('<svg xmlns="http://www.w3.org/2000/svg" style="display:none" aria-hidden="true">'
            + "".join(f'<symbol id="g-{c}" viewBox="-1 -1 2 2">{svg_body(c)}</symbol>'
                      for c in GRAIN_TYPES)
            + "</svg>")
