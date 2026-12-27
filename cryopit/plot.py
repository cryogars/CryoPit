"""Server-side snow-profile figure (the CryoPit reference figure).

render_profile(payload) -> PNG bytes. Two panels sharing the height axis:
stratigraphy (hand hardness, ICSSG grain colors/symbols, wetness strip) and
density + temperature. The density panel draws the GAP-FILLED interval-mean
column from cryopit.density: measured intervals hatched with mean±half-range
whiskers (whiskers span the full extent of edge-extended intervals);
gap-filled intervals dashed, grey, whisker-free.

Thread-safety: it uses the object-oriented Figure/Agg API only (no pyplot
global state), but that is not enough. Matplotlib's text machinery is shared,
so render_profile draws one figure at a time per process (_RENDER_LOCK).
Grain symbols are vector paths from cryopit.grains, so they stay sharp in the
PDF.
"""
import io
import threading

import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.patches import Patch, PathPatch
from matplotlib.lines import Line2D
from matplotlib.offsetbox import DrawingArea, AnnotationBbox
from matplotlib.path import Path
from matplotlib.transforms import Affine2D, ScaledTranslation, blended_transform_factory
from matplotlib import rcParams
from matplotlib.colors import to_rgba

from . import grains
from .density import analyze, surface, SRC_MEASURED, SRC_CLIPPED, SRC_EXT_TOP, SRC_EXT_BOTTOM

rcParams["hatch.linewidth"] = 0.6

# Official ICSSG main-class colors (Fierz et al., 2009). Subtypes inherit
# their main class (2-letter prefix). MFcr is special-cased: white with
# vertical striping + black edge, so a crust can never vanish white-on-white.
ICSSG_COLOR = {"PP": "#00FF00", "MM": "#FFD700", "DF": "#228B22", "RG": "#FFB6C1",
               "FC": "#ADD8E6", "DH": "#0000FF", "SH": "#FA00FF", "MF": "#FF0000",
               "IF": "#00FFFF"}

# D is WHITE by design: "color means water" everywhere — a dry segment
# shows none in the strip just as it casts no band in the guides.
# (Grey remains the wetness-not-recorded fallback, now clearly distinct.)
WET_COLOR = {"D": "#ffffff", "M": "#4fc3f7", "W": "#1565c0", "V": "#5e35b1", "S": "#37474f"}
WET_LABEL = {"D": "Dry", "M": "Moist", "W": "Wet", "V": "Very wet", "S": "Slush"}
WET_TEXT = {"D": "black", "M": "black", "W": "white", "V": "white", "S": "white"}

HH_ORDER = ["F", "4F", "1F", "P", "K", "I"]
HH_VALUE = {h: i ** 2 + 1 for i, h in enumerate(HH_ORDER)}   # quadratic hardness scale

GAPFILL_FC, GAPFILL_EC = "#f2f2f2", "#333333"
NOHARD_EC = "#8a8a8a"   # edge of a layer whose hardness was not recorded
NOWET_FC = "lightgrey"  # the strip where wetness was not recorded
STRIP_PT, STRIP_GAP_PT = 14, 5   # the wetness strip's width and its distance from the bars, in points
STRIP_LETTER = 8                 # its letter, where the layer is tall enough for one
SYMBOL_PT = 16          # a grain symbol's square, in points
CODE_FONTSIZE = 9
LABEL_SCALE_MIN = 0.72  # labels shrink this far (6.5 pt codes) before the page grows past 16 in

# Layer boundaries are the only thing separating two consecutive layers of the
# same grain type, so they are drawn as a full-strength black line rather than
# an alpha-faded one.
EDGE_LW = 1.3

_PATH_CODES = {"M": Path.MOVETO, "L": Path.LINETO}


def _grain_color(code):
    return ICSSG_COLOR.get(code, ICSSG_COLOR.get((code or "")[:2], "grey"))


def _symbol_path(ops):
    """grains.py path operations as a matplotlib Path in the 2 x 2 box."""
    verts, codes = [], []
    for op in ops:
        if op[0] == "Z":
            verts.append(verts[-1])
            codes.append(Path.CLOSEPOLY)
        elif op[0] == "C":
            verts += [op[1:3], op[3:5], op[5:7]]
            codes += [Path.CURVE4] * 3
        else:
            verts.append(op[1:3])
            codes.append(_PATH_CODES[op[0]])
    return Path(verts, codes)


def _symbol_box(code, size=SYMBOL_PT):
    """The ICSSG symbol for a grain code as vector paths in a square ``size``
    points wide, or None when the code has none (blank): the code is printed
    beside it."""
    shapes = grains.SYMBOLS.get(code)
    if not shapes:
        return None
    half = size / 2
    box = DrawingArea(size, size)
    for kind, ops, width in shapes:
        path = _symbol_path(ops)
        path = Path(path.vertices * half + half, path.codes)
        if kind == "fill":
            box.add_artist(PathPatch(path, facecolor="black", edgecolor="none", lw=0))
        else:
            box.add_artist(PathPatch(path, facecolor="none", edgecolor="black", lw=width * half,
                                     joinstyle="miter", capstyle="butt"))
    return box


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _declutter(mids, min_sep, lo=None, hi=None):
    """Place annotation labels so they never overlap, stay in surface->ground
    order, and stay INSIDE [lo, hi].

    The old version walked the list from the surface down and pushed each label
    that was too close to its predecessor further down. Two consequences, both
    visible on a real pit:

      * All displacement accumulated downward. Every label absorbed the sum of
        the crowding above it, so the deepest labels drifted furthest from the
        layers they name while the shallow ones did not move at all.

      * There was no floor. Capacity was exactly axis/min_sep labels; beyond
        that the cascade simply ran off the bottom of the plot. Those text
        artists still count for layout, so tight_layout() shrank the whole
        stratigraphy panel to make room for them — 689 px of panel at 18 layers
        became 149 px at 40, which made EVERY layer a hairline, not just the
        thin ones. That, not thin layers as such, was the real failure.

    This is the same problem as isotonic regression. Substituting
    u_i = y_i + i*min_sep turns "consecutive labels at least min_sep apart"
    into "u is non-increasing", and pool-adjacent-violators then finds the
    arrangement with the smallest total squared movement from where the labels
    wanted to be. Crowded runs settle around their own centre of mass instead
    of being shoved one way, so displacement is shared rather than accumulated.

    When even min_sep * (n-1) will not fit between lo and hi, the separation is
    reduced to what does fit. Labels crowd — that is unavoidable — but they
    crowd inside the panel instead of destroying it.
    """
    n = len(mids)
    if n == 0:
        return []
    order = sorted(range(n), key=lambda k: -mids[k])    # surface -> ground
    sep = float(min_sep)
    if lo is not None and hi is not None and n > 1:
        sep = min(sep, (hi - lo) / (n - 1))
    sep = max(sep, 0.0)

    want = [mids[order[i]] + i * sep for i in range(n)]
    # PAVA for a non-increasing sequence: merge any block that violates the
    # order into its weighted mean.
    blocks = []                                     # [value, count]
    for x in want:
        cur = [x, 1]
        while blocks and blocks[-1][0] < cur[0]:
            v, c = blocks.pop()
            cur = [(v * c + cur[0] * cur[1]) / (c + cur[1]), c + cur[1]]
        blocks.append(cur)
    u = []
    for v, c in blocks:
        u.extend([v] * c)
    ys = [u[i] - i * sep for i in range(n)]

    # Slide the whole stack back inside the axis. It fits by construction after
    # the sep reduction above, so one shift can never push the other end out.
    if lo is not None and min(ys) < lo:
        ys = [y + (lo - min(ys)) for y in ys]
    if hi is not None and max(ys) > hi:
        ys = [y - (max(ys) - hi) for y in ys]

    out = [0.0] * n
    for i, k in enumerate(order):
        out[k] = ys[i]
    return out


# Matplotlib is not thread-safe. Two figures built at once in one process can
# fail inside its shared text machinery: on a cold cache, two threads drawing
# the density axis label made the mathtext parser raise a ParseException in
# one of them. So a process draws one profile at a time, which also bounds
# the memory rendering takes to one figure; a second caller waits its turn.
_RENDER_LOCK = threading.Lock()


def render_profile(payload, dpi=150, fmt="png"):
    """Render the profile figure for a pit payload.

    ``fmt`` may be ``"png"``, ``"pdf"``, or ``"both"``. The combined mode
    constructs the Matplotlib figure once and writes both archive formats from
    that same figure, avoiding a second full profile construction. It returns
    ``(png_bytes, pdf_bytes_or_none)``; PDF remains best-effort exactly as in
    the archive workflow. A process draws one figure at a time (_RENDER_LOCK).

    Raises cryopit.density.DensityValidationError on inverted intervals.
    """
    with _RENDER_LOCK:
        return _render_profile(payload, dpi, fmt)


def _render_profile(payload, dpi, fmt):
    if fmt not in {"png", "pdf", "both"}:
        raise ValueError(f"Unsupported profile format: {fmt!r}")
    m = payload.get("meta") or {}
    strat = [r for r in (payload.get("stratigraphy") or [])
             if _num(r.get("top")) is not None and _num(r.get("bottom")) is not None]
    strat.sort(key=lambda r: -_num(r["top"]))
    temp = [r for r in (payload.get("temperature") or [])
            if _num(r.get("height")) is not None and _num(r.get("temp")) is not None]
    temp.sort(key=lambda r: -_num(r["height"]))

    density = payload.get("density") or []
    _th = [_num(r["height"]) for r in temp]
    hs = surface(m.get("total_depth"), density, strat) or max([0.0] + _th) or 100.0
    # HEIGHT AXIS, shared by every panel. It normally runs from just below the
    # ground to just above the surface, but it stretches to fit every
    # temperature reading and layer: soil readings (down to -10 cm), and
    # readings and layer tops above an uneven surface (up to HS + 10 cm), are
    # valid data, and a fixed frame cut them off the figure. Layers are drawn
    # where they were recorded; the density column stops at HS, as SWE does.
    # The margin clears a reading's marker, not just its centre: 2 cm left a
    # soil reading's dot cut in half by the frame.
    _m = max(3.0, 0.025 * hs)
    y_lo = min([-3.0] + [h - _m for h in _th])
    y_hi = max([hs * 1.07 + 2] + [h + _m for h in _th + [_num(r["top"]) for r in strat]])
    den = analyze(density, hs, payload.get("stratigraphy"),
                  method=m.get("density_resolution_method"))

    # FIGURE SIZE grows with the number of layers.
    #
    # It used to be a fixed 9 x 7.2 in, which fixed the annotation lane's
    # capacity too: labels need a minimum vertical pitch, so a fixed height is a
    # fixed number of labels no matter how deep the pit. A 40-layer pit had
    # nowhere to put them. Snow profiles are naturally tall documents; letting
    # the figure grow is the honest answer and it buys back px/cm for the thin
    # layers at the same time. The width follows gently so a 16-inch figure does
    # not come out as a ribbon.
    n_lay = len(strat)
    # LANE PITCH: every grain symbol fits one SYMBOL_PT square (grains.py), so
    # a lane is that tall when the pit has symbols, or one line of code text,
    # plus a hair. Points, not pixels, so the pitch agrees in PNG and PDF.
    sym_h_pt = SYMBOL_PT if any(grains.SYMBOLS.get(r.get("gtype") or "") for r in strat) else 0.0
    lane_in = max(sym_h_pt / 72.0, CODE_FONTSIZE * 1.35 / 72.0) + 0.035

    # The figure then grows to fit that pitch, not a fixed guess.
    #
    # The 1.5 is slack, and it is what keeps labels ON their layers. At 1.06 the
    # lane is exactly full, so the placer has to spread labels evenly and a
    # clustered pit drags them up to 12 cm from the layer they name. Measured on
    # a 17-layer pit: 1.06 -> 11.8 cm worst drift, 1.35 -> 5.9, 1.50 -> 4.2, and
    # past that the page grows faster than the drift falls.
    fig_h = min(16.0, max(7.2, n_lay * lane_in * 1.50 + 2.6))

    # PAGE HEIGHT ALSO BUYS VERTICAL RESOLUTION, not just lane room.
    #
    # Halving the lane pitch let the page shrink, and that quietly took the
    # thin layers down with it: a 1 cm layer needs a couple of points of bar
    # left after its boundary stroke or its grain colour is gone. So the height
    # is the larger of what the lane needs and what the thinnest COLOURED layer
    # needs. Pale layers (MFcr, and anything else drawn white) are excluded
    # because they keep their full outline at any thickness and read as a dark
    # line — they are not competing for pixels.
    _thin = [(_num(r["top"]) - _num(r["bottom"])) for r in strat
             if (r.get("gtype") or "") != "MFcr"
             and _grain_color(r.get("gtype") or "") != "grey"
             and (_num(r["top"]) - _num(r["bottom"])) > 0]
    if _thin:
        _span = y_hi - y_lo
        _axes_needed = 3.2 * _span / (72.0 * min(_thin))
        fig_h = min(16.0, max(fig_h, _axes_needed + 2.6))

    # MORE LAYERS THAN THE PAGE HAS LANES FOR (about 50 at 16 in). The labels
    # used to keep their size and pile up: 100 layers put 16 pt symbols 10 pt
    # apart. They now shrink to what fits, so they never overlap. Past
    # LABEL_SCALE_MIN the page grows instead, up to 24 in (about 115 layers);
    # beyond that they shrink further, and stay sharp in the PDF.
    def _label_scale():
        return min(1.0, (fig_h - 2.6) / max(n_lay * lane_in, 1e-9))
    if _label_scale() < LABEL_SCALE_MIN:
        fig_h = min(24.0, n_lay * lane_in * LABEL_SCALE_MIN + 2.6)
    label_scale = _label_scale()
    symbol_pt, code_pt = SYMBOL_PT * label_scale, CODE_FONTSIZE * label_scale
    lane_in *= label_scale
    fig_w = min(12.0, 9.0 + 0.30 * (fig_h - 7.2))
    fig = Figure(figsize=(fig_w, fig_h))

    # Axis geometry, needed by both the bar loop (hairline edge taper) and the
    # annotation lane (label pitch). Declared once, here, so the two cannot
    # disagree about how tall the panel is.
    axes_in = max(2.0, fig_h - 2.6)      # panel height after title/labels/legend
    FigureCanvasAgg(fig)
    ax3, ax1 = fig.subplots(1, 2, sharey=True,
                            gridspec_kw={"width_ratios": [1.15, 1]})
    # the auto title (pit · location · date · recorder) can be overridden by
    # an optional custom figure title from §10
    # Three states, and they are genuinely different:
    #   figure_title missing/None -> auto title from pit · location · date
    #   figure_title == ""        -> the user ticked "No title": draw none
    #   figure_title == "text"    -> use it verbatim
    # An `or` chain cannot express this, because "" and None are both falsy.
    ft = m.get("figure_title")
    if ft is not None and str(ft).strip() == "":
        title = ""
    else:
        title = (str(ft).strip() if ft else "") or " · ".join(
            x for x in [m.get("pit_id"), m.get("location"), m.get("date")] if x)
    title = title.replace("\ufeff", "")     # an invisible mark that matplotlib cannot put in a PDF
    if title:
        # In inches from the top, not a share of the page: at 0.97 a 16-inch
        # page put the title level with the temperature axis's own label, and
        # a title of ordinary length ran into it.
        # parse_math off: a title is somebody's words. Two $ in a place name set
        # what stood between them as a formula, or stopped the archive.
        fig.suptitle(title, fontsize=13, y=1 - 0.05 / fig_h, va="top", parse_math=False)

    # ---- stratigraphy panel -------------------------------------------------
    # A layer with no hardness recorded claims no width, so the panel spans the
    # recorded ones (to P when none is, rather than a sliver).
    hmax = max([HH_VALUE[r["hardness"]] for r in strat if r.get("hardness") in HH_VALUE]
               or [HH_VALUE["P"]])
    pad = 8.5

    # THE WETNESS STRIP is a letter wide and a little more, on every pit. It was
    # drawn in units of hardness: three times as wide on a soft pit as on one
    # with ice, for the same small letter. Its x is points from the bars' zero.
    _from_zero = Affine2D().scale(1 / 72) + fig.dpi_scale_trans + ScaledTranslation(0, 0, ax3.transData)
    strip = blended_transform_factory(_from_zero, ax3.transData)
    _room_px = (STRIP_GAP_PT + STRIP_PT + 4) * fig.dpi / 72

    def _frame(left):
        """The panel from ``left`` units of hardness to just past the strip."""
        ax3.set_xlim(left, -left * _room_px / (ax3.get_window_extent().width - _room_px))

    # HAIRLINE EDGE TAPER.
    #
    # The boundary stroke is a fixed width in points while the bar it outlines
    # is a fixed height in CENTIMETRES, so on a thin layer the two collide: a
    # 0.5 cm crust in a 130 cm pit is about 2.8 px tall at 150 dpi and its two
    # 1.3 pt edges are about 2.7 px between them. The stroke eats the bar, the
    # layer renders as a black line, and the ICSSG colour — the thing that says
    # WHICH crust it is — is gone. Twelve stacked crusts became one black smear
    # while the annotation lane still cheerfully labelled all twelve.
    #
    # Raising dpi does not help: the stroke scales with it, so the ratio is
    # unchanged. Neither does the taller figure, for a 0.5 cm layer in a deep
    # pit — that would need a 40-inch page.
    #
    # So the stroke gives way instead, in POINTS so it behaves the same in the
    # PNG and the vector PDF. Thick layers keep the full boundary, which is
    # doing real work separating two layers of the same grain type. Below about
    # 2 pt of bar the edge tapers, and below ~1.2 pt it goes altogether and the
    # layer is drawn as pure colour.
    #
    # Position is untouched: only the STROKE changes, never the height or the
    # midpoint, so layer boundaries still line up with the density intervals
    # across the shared y-axis, and nothing below a thin layer shifts.
    pt_per_cm = (axes_in * 72.0) / max(y_hi - y_lo, 1e-9)

    def _pale(colour):
        """True when a face is too light to be seen without its outline."""
        r, g, b, _a = to_rgba(colour)
        return (0.299 * r + 0.587 * g + 0.114 * b) > 0.93

    def _edge_lw(thickness_cm, face, base=EDGE_LW):
        # A PALE FACE KEEPS ITS FULL OUTLINE, however thin the layer.
        #
        # MFcr is drawn white with a hatch, so its black edge IS the layer, and
        # the "D" wetness strip is white for the same reason. Taper those and a
        # hairline crust does not merely lose its colour — it disappears
        # completely, which is worse than the black smear the taper exists to
        # cure. MFcr is also the grain type most often only a centimetre thick,
        # so this is the common case, not a corner. A thin crust drawn as a dark
        # line is the honest rendering: the hatch cannot resolve at three pixels
        # anyway.
        if _pale(face):
            return base
        th_pt = thickness_cm * pt_per_cm
        if th_pt >= 2.0 + base:
            return base
        return max(0.0, min(base, (th_pt - 1.2) / 2.0))

    def _lettered(thickness_cm):
        """True when the strip has room for the letter; beside the code otherwise."""
        return thickness_cm * pt_per_cm >= STRIP_LETTER + 1

    for r in strat:
        top, bottom = _num(r["top"]), _num(r["bottom"])
        mid, th = (top + bottom) / 2, top - bottom
        # TRUE HEIGHT, always (user/community decision): a 0.3 cm crust is
        # drawn at 0.3 cm. Hairlines stay identifiable because grain symbols
        # and codes live in the annotation lane with leader lines to the true
        # midpoint, and a thin layer's wetness letter rides the lane code.
        dth = th
        hh = HH_VALUE.get(r.get("hardness"))
        code = r.get("gtype") or ""
        if hh is None:
            # Not recorded. It drew as an F bar, the softest class: a value
            # nobody gave. A dashed, unfilled outline across the panel marks the
            # layer without a width to read; the key says what it means.
            ax3.barh(mid, hmax, height=dth, left=0, facecolor="none",
                     edgecolor=NOHARD_EC, linestyle="--", lw=_edge_lw(th, "white"), zorder=3)
        elif code == "MFcr":
            ax3.barh(mid, hh, height=dth, left=0, color="white", hatch="|||",
                     edgecolor="black", lw=_edge_lw(th, "white"), zorder=3)
        else:
            # alpha goes on the FACE colour only. Passing alpha= to barh fades
            # the edge as well, which turned the black boundary grey — and two
            # consecutive layers of the same grain type then read as one block,
            # because the only thing separating them is that shared edge.
            face = to_rgba(_grain_color(code), 0.7)
            ax3.barh(mid, hh, height=dth, left=0, color=face,
                     edgecolor="black", lw=_edge_lw(th, face), zorder=3)
        wet = (r.get("wetness") or "").strip()
        wface = WET_COLOR.get(wet, NOWET_FC)
        ax3.barh(mid, STRIP_PT, height=dth, left=STRIP_GAP_PT, transform=strip, color=wface,
                 edgecolor="black", lw=_edge_lw(th, wface, EDGE_LW * 0.8), zorder=3)
        if wet and _lettered(th):
            ax3.text(STRIP_GAP_PT + STRIP_PT / 2, mid, wet, transform=strip, ha="center", va="center_baseline",
                     fontsize=STRIP_LETTER, fontweight="bold", color=WET_TEXT.get(wet, "black"))
        # Wetness guides (moist and wetter): a faint band behind the density
        # panel at the layer's exact extent. The 12% density-axis headroom
        # guarantees a band sliver stays visible past even a near-ice bar.
        # Dry pits render with no guides at all.
        if wet in ("M", "W", "V", "S"):
            ax1.axhspan(bottom, top, color=WET_COLOR[wet], alpha=0.13, zorder=0)
    _frame(hmax + pad)
    ticks = [v for h, v in HH_VALUE.items() if v <= hmax]
    ax3.set_xticks(sorted(ticks))
    ax3.set_xticklabels([h for h in HH_ORDER if HH_VALUE[h] <= hmax])
    ax3.grid(axis="x", ls=":", alpha=0.5)
    # Below the axis everything is placed in points, so a tall page keeps the
    # labels beside the axis they name.
    def _below(points, x=ax3.transData):
        return (blended_transform_factory(x, ax3.transAxes)
                + ScaledTranslation(0, -points / 72.0, fig.dpi_scale_trans))
    ax3.annotate("", xy=(0, 0), xycoords=ax3.get_xaxis_transform(), xytext=(0, -30),
                 textcoords="offset points", annotation_clip=False,
                 arrowprops={"arrowstyle": "-", "color": "#555", "lw": 1.2, "shrinkA": 0, "shrinkB": 0})
    # centered over the FULL zone left of the divider (bars + annotation
    # lane), not just the bar span — an all-F pit (hmax=1) would otherwise
    # push the label into the divider and the Wetness label
    _hh_label = ax3.text((hmax + pad) / 2, 0, "Hand Hardness",
                         transform=_below(22), ha="center",
                         va="top", fontsize=11)
    # vertical, larger wetness label alongside the strip
    ax3.text(STRIP_GAP_PT + STRIP_PT / 2, 0, "Wetness",
             transform=_below(8, _from_zero), ha="center", va="top",
             fontsize=11.5, rotation=90, style="italic", color="#333")
    ax3.yaxis.tick_right()
    ax3.yaxis.set_label_position("right")
    ax3.set_ylim(y_lo, y_hi)

    mids = [( _num(r["top"]) + _num(r["bottom"])) / 2 for r in strat]

    # LANE GEOMETRY, MEASURED.
    #
    # The lane used to sit at fixed fractions of `pad` (0.40 and 0.80), which is
    # a guess about how much room a symbol and a code need. It is wrong by a
    # factor of four between pits, because hardness sets the x-range: the same
    # code is one data unit wide on a soft pit and four on one containing ice.
    # One draw gives a renderer, and the symbol width, the code width and the
    # gaps are then read off the axis actually being drawn.
    #
    # A two-column lane was built and measured as an alternative (it halves the
    # pitch and returns the page to 7.2 in, at 2.04 cm of drift). Single column
    # on a taller page was preferred: it keeps one unbroken line of symbols
    # down the side of the profile, which is how a snow-pit sheet is read.
    fig.canvas.draw()
    _r0 = fig.canvas.get_renderer()
    # Empty stratigraphy is a normal in-progress state.  Keep the renderer
    # defensive even though the browser avoids requesting a completely blank
    # profile: temperature/density-only profiles must still render, and direct
    # callers must never trip max() on an empty layer list.
    _longest = max((f"{(r.get('gtype') or '')} (W)" for r in strat), key=len, default="")
    _probe = ax3.text(0, 0, _longest, fontsize=code_pt)
    code_px = _probe.get_window_extent(_r0).width
    _probe.remove()
    _px = fig.dpi / 72.0
    sym_px, gap_px = symbol_pt * _px, 4.0 * _px        # 4 pt between elements

    # THE GUTTER, where leaders change height.
    #
    # A leader ran straight from the end of its bar to its label. It crossed
    # the longer bars above and below on the way, and that of the hardest layer,
    # whose bar ends beside the lane, was a vertical stroke: in a stack of
    # crusts they fell on one another and no label could be followed to its
    # layer. A leader now runs level with its own layer, where there is nothing
    # but its own bar, as far as the hardest bar reaches, and only then slants
    # to its label. Labels keep the layers' order, so no two leaders cross.
    # The gutter is wider when labels sit further from their layers.
    min_sep = (y_hi - y_lo) * lane_in / axes_in
    _half = min_sep / 2                                # a whole label inside the frame
    label_ys = _declutter(mids, min_sep, y_lo + _half, y_hi - _half)
    _drift_pt = max((abs(y - m) for y, m in zip(label_ys, mids)), default=0.0) * pt_per_cm
    gutter_px = min(54.0, 16.0 + 0.30 * _drift_pt) * _px

    # The lane takes the room it needs, and the bars the rest: `pad` data units
    # as before, or more when the panel is too narrow for the lane at that scale.
    _lane_px = gutter_px + sym_px + gap_px + code_px + 2 * gap_px
    _panel_px = ax3.get_window_extent(_r0).width - _room_px      # what the strip leaves
    pad = max(pad, _lane_px * hmax / max(_panel_px - _lane_px, 1.0))
    _frame(hmax + pad)
    _hh_label.set_x((hmax + pad) / 2)
    _dx_per_px = (hmax + pad) / _panel_px

    # data x grows leftwards (the axis is inverted), so each successive slot
    # sits further from the bars
    lane_g = hmax + 0.3 + gutter_px * _dx_per_px                      # leaders reach their label
    lane_s = lane_g + (gap_px * 0.4 + sym_px / 2) * _dx_per_px        # symbol
    lane_t = lane_s + (sym_px / 2 + gap_px + code_px / 2) * _dx_per_px  # code beside it
    # MINIMUM LABEL PITCH, in centimetres of snow.
    #
    # This was hs * 0.050 — five per cent of the axis. That is a constant
    # FRACTION of the panel, so capacity was pinned at 20 labels for every pit
    # ever drawn, however deep and however tall the figure. What actually sets
    # the pitch is how much room a symbol and its code need on paper, so it is
    # derived from those instead and converted into data units through the axis
    # that is really being drawn. Now that the figure grows with layer count
    # (above), capacity grows with it.
    # (`min_sep`, above: the gutter depends on it.)
    _lane_texts = []
    for r, y in zip(strat, label_ys):
        code = r.get("gtype") or ""
        box = _symbol_box(code, symbol_pt)
        if box is not None:
            # pad=0: AnnotationBbox otherwise adds 0.4 * font size of padding on
            # every side. With frameon=False that padding draws nothing, but it
            # still occupies space, so the symbol's real footprint was about
            # 8 pt taller than its square and the lane pitch could not be
            # predicted from the symbol alone.
            ax3.add_artist(AnnotationBbox(box, (lane_s, y), frameon=False, pad=0.0))
        # layers too thin to inscribe their wetness letter in the strip get it
        # appended to the lane code instead: "IF (D)"
        wet = (r.get("wetness") or "").strip()
        lane_code = f"{code} ({wet})" if wet and not _lettered(_num(r["top"]) - _num(r["bottom"])) else code
        _lane_texts.append(ax3.text(lane_t, y, lane_code, ha="center", va="center",
                                    fontsize=code_pt, color="black"))
        mid = (_num(r["top"]) + _num(r["bottom"])) / 2
        ax3.plot([HH_VALUE.get(r.get("hardness"), hmax), hmax + 0.3, lane_g],
                 [mid, mid, y], color="#777", lw=0.6, alpha=0.8, solid_joinstyle="round")

    # WIDEN THE PANEL TO FIT THE LANE.
    #
    # `pad` is a fixed 8.5 data units, which leaves the lane code 1.7 units of
    # room either side of its centre. That is enough for "MFcr" but not for
    # "MFcr (D)" — the wetness suffix a thin layer gets when its strip is too
    # narrow to letter — so the widest labels crossed the panel border by about
    # 5 px. The labels the suffix is added to are exactly the thin ones, so the
    # overflow appeared precisely on the pits that were already crowded.
    #
    # Measured rather than estimated: one draw gives a renderer, the text
    # extents are converted back into data units, and the limit is set to hold
    # them. Guessing a character width would break on the next long code.
    fig.canvas.draw()
    _rend = fig.canvas.get_renderer()
    _inv = ax3.transData.inverted()
    _need = hmax + pad
    for _t in _lane_texts:
        _bb = _t.get_window_extent(_rend)
        # the x-axis is inverted, so the box's SMALLEST pixel x is its largest
        # data x — the edge that can escape the panel
        _need = max(_need, _inv.transform((_bb.x0, _bb.y0))[0] + 0.35)
    if _need > hmax + pad + 1e-9:
        _frame(_need)
        _hh_label.set_x(_need / 2)      # keep "Hand Hardness" centred under it

    # F and 4F are one unit apart. With ice in the pit the axis reaches 26, and
    # their names ran together as "4FF": then each stands beside its own line.
    fig.canvas.draw()
    _soft = [t for t in ax3.get_xticklabels() if t.get_text() in ("F", "4F")]
    if len(_soft) == 2:
        _f, _4f = (t.get_window_extent(_rend) for t in _soft)
        if _f.x0 - _4f.x1 < 3 * _px:
            _soft[0].set_ha("left")
            _soft[1].set_ha("right")

    # ---- density + temperature panel ---------------------------------------
    measured_like = (SRC_MEASURED, SRC_CLIPPED, SRC_EXT_TOP, SRC_EXT_BOTTOM)
    for r in den["column"]:
        mid, th = (r["top"] + r["bottom"]) / 2, r["top"] - r["bottom"]
        src = r["source"]
        if src in measured_like or src.startswith("measured"):
            # measured stretch hatched; any edge-extension stretch shaded;
            # ONE whisker at the merged midpoint spanning the applied extent
            meas_top = r.get("meas_top", r["top"])
            meas_bot = r.get("meas_bottom", r["bottom"])
            ax1.barh((meas_top + meas_bot) / 2, r["value"], height=meas_top - meas_bot,
                     edgecolor="black", color="white", hatch="/", lw=1.0)
            if meas_top < r["top"] - 1e-9:      # top extension
                ax1.barh((r["top"] + meas_top) / 2, r["value"], height=r["top"] - meas_top,
                         edgecolor=GAPFILL_EC, color=GAPFILL_FC, lw=1.1, ls="--")
            if meas_bot > r["bottom"] + 1e-9:   # bottom extension
                ax1.barh((meas_bot + r["bottom"]) / 2, r["value"], height=meas_bot - r["bottom"],
                         edgecolor=GAPFILL_EC, color=GAPFILL_FC, lw=1.1, ls="--")
            if r.get("err"):
                ax1.errorbar(r["value"], mid, xerr=r["err"], fmt="none",
                             ecolor="black", capsize=4, lw=1.2)
        else:
            ax1.barh(mid, r["value"], height=th, edgecolor=GAPFILL_EC,
                     color=GAPFILL_FC, lw=1.1, ls="--")
    xmax = max([r["value"] + (r.get("err") or 0) for r in den["column"]] or [100])
    ax1.set_xlim(0, xmax * 1.12)   # headroom: bars never touch the right edge
    ax1.set_xlabel(r"Density [$\mathregular{kg\,m^{-3}}$]", color="black")
    ax1.set_ylabel("Height above ground [cm]", color="black")

    ax2 = ax1.twiny()
    if temp:
        ax2.plot([r["temp"] for r in temp], [r["height"] for r in temp],
                 color="red", marker="o", ms=4)
        # Every reading on the figure, 0 °C always in view. The axis stopped at
        # +0.5 °C, so a warm reading (+1 to +10 °C warns but archives) was drawn
        # off the edge; a reading at 0 sat on the frame.
        ts = [r["temp"] for r in temp]
        lo, hi = min(min(ts), 0.0), max(max(ts), 0.0)
        pad = max(0.5, 0.06 * (hi - lo))
        ax2.set_xlim(min(lo - pad, -1), hi + pad)
    else:
        ax2.set_xlim(-1, 0.5)
    ax2.axvline(0, color="red", ls=":", alpha=0.5)
    ax2.set_xlabel("Temperature [°C]", color="black")
    ax2.grid(axis="x", ls="--", alpha=0.4)

    # ---- footer legends -----------------------------------------------------
    # The key names what the figure shows and nothing else, each side its own.
    in_strip = {(r.get("wetness") or "").strip() for r in strat}
    wet_leg = [Patch(facecolor=WET_COLOR[w], edgecolor="black", label=f"{w} — {WET_LABEL[w]}")
               for w in WET_LABEL if w in in_strip]
    gap_leg = []
    if any(r.get("hardness") not in HH_VALUE for r in strat):
        gap_leg.append(Patch(facecolor="none", edgecolor=NOHARD_EC, linestyle="--",
                             label="Hardness not recorded"))
    if in_strip - set(WET_LABEL):
        gap_leg.append(Patch(facecolor=NOWET_FC, edgecolor="black", label="Wetness not recorded"))
    any_filled = any(
        (not r["source"].startswith("measured"))
        or r.get("meas_top", r["top"]) != r["top"]
        or r.get("meas_bottom", r["bottom"]) != r["bottom"]
        for r in den["column"])
    den_leg = []
    if any(r["source"].startswith("measured") for r in den["column"]):
        den_leg.append(Patch(facecolor="white", edgecolor="black", hatch="//",
                             label="Density (measured, mean ± half-range)"))
    if any_filled:
        den_leg.append(Patch(facecolor=GAPFILL_FC, edgecolor=GAPFILL_EC, ls="--",
                             label="Gap-filled / extended interval"))
    if temp:
        den_leg.append(Line2D([], [], color="red", marker="o", ms=4, label="Temperature"))
    if any((r.get("wetness") or "").strip() in ("M", "W", "V", "S") for r in strat):
        den_leg.append(Patch(facecolor=WET_COLOR["W"], alpha=0.25,
                             label="Moist+ layer"))
    if wet_leg:
        fig.legend(handles=wet_leg, loc="lower left", bbox_to_anchor=(0.02, -0.25 / fig_h),
                   ncol=len(wet_leg), fontsize=8, title="Wetness (strip)",
                   title_fontsize=8, frameon=False)
    if gap_leg:        # between the axis and the strip's key
        fig.legend(handles=gap_leg, loc="lower left", bbox_to_anchor=(0.02, 0.20 / fig_h),
                   ncol=len(gap_leg), fontsize=8, frameon=False)
    if den_leg:
        fig.legend(handles=den_leg, loc="lower right", bbox_to_anchor=(0.99, -0.40 / fig_h),
                   ncol=1, fontsize=8, frameon=False)
    fig.tight_layout(rect=[0, 0.15 / fig_h, 1, 1])
    _frame(ax3.get_xlim()[0])           # the panel has its final width now

    def _save_pdf():
        # PDF is vector: this figure is line art (bars, rules, text, a few
        # markers), so it stores as instructions rather than pixels. dpi is
        # meaningless for vector output and is not passed. CreationDate is
        # omitted deliberately so repeat archives remain byte-reproducible.
        buf = io.BytesIO()
        fig.savefig(buf, format="pdf", bbox_inches="tight", metadata={
            "Title": title or "Snow pit profile",
            "Creator": "CryoPit",
            "CreationDate": None,
        })
        return buf.getvalue()

    def _save_png():
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
        return buf.getvalue()

    if fmt == "pdf":
        return _save_pdf()
    if fmt == "png":
        return _save_png()

    # Archive mode: build the expensive figure once, then serialize
    # both derivatives. PNG is required by the archive lifecycle; PDF has
    # historically been best-effort and remains so here. Writing PNG first
    # preserves that contract even if the vector backend fails afterwards.
    png = _save_png()
    try:
        pdf = _save_pdf()
    except Exception:
        pdf = None
    return png, pdf
