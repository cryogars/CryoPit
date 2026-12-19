"""Grain shapes and their symbols (cryopit/grains.py):  python3 tests/test_grains.py

The classification's list lives in two places: grains.CLASSES, which the server
and the figure use, and GRAINS in static/js/00_core.js, which the form uses.
These tests keep the two identical, and hold the symbols to what the figure,
the grain picker and the page's SVG sprite rely on: one drawing per code,
distinct except where the classification itself shares one, and nothing drawn
outside the symbol's square.
"""
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from cryopit import grains  # noqa: E402

# The subclasses the classification draws with their class's symbol.
SHARED = {"MMrp": "MM", "DFdc": "DF", "RGlr": "RG", "FCso": "FC",
          "DHcp": "DH", "SHsu": "SH", "IFil": "IF"}
SVG = "{http://www.w3.org/2000/svg}"


def _form_grains():
    """GRAINS from the form's 00_core.js, as nested lists."""
    with open(os.path.join(ROOT, "cryopit", "static", "js", "00_core.js"), encoding="utf-8") as fh:
        src = fh.read()
    body = re.search(r"const GRAINS=(\[.*?\]);\n", src, re.S).group(1)
    # an array of single-quoted strings: JSON once the quotes are double
    return json.loads(body.replace("'", '"'))


def test_the_form_lists_exactly_the_classification():
    """Same classes, subclasses, names and order in the form and in grains.py:
    the form shows the names, and the server accepts the codes."""
    want = [[cls, name, [list(sub) for sub in subs]] for cls, name, subs in grains.CLASSES]
    assert _form_grains() == want, "GRAINS in 00_core.js differs from grains.CLASSES"
    assert len(grains.CLASSES) == 9
    assert sum(len(subs) for _, _, subs in grains.CLASSES) == 37
    assert len(grains.GRAIN_TYPES) == len(set(grains.GRAIN_TYPES)) == 46
    for cls, _, subs in grains.CLASSES:
        assert re.fullmatch(r"[A-Z]{2}", cls), cls
        for code, _ in subs:
            assert re.fullmatch(cls + r"[a-z]{2}", code), f"{code} is not a {cls} subclass code"
    assert set(grains.NAMES) == set(grains.GRAIN_TYPES)


def test_every_code_has_a_symbol():
    assert set(grains.SYMBOLS) == set(grains.GRAIN_TYPES)
    for code in grains.GRAIN_TYPES:
        assert grains.SYMBOLS[code], f"{code} has no shapes"
        for kind, ops, width in grains.SYMBOLS[code]:
            assert kind in ("stroke", "fill"), (code, kind)
            assert ops and ops[0][0] == "M", f"{code}: a path starts with a move"
            assert (width > 0) == (kind == "stroke"), (code, kind, width)


def test_symbols_differ_except_where_the_classification_shares_one():
    """A code drawn with another code's symbol is how six came out wrong before:
    PPsd, PPgp and PPrm drew the + of PP, and MF drew the cluster of MFcl. Only
    the seven subclasses the classification draws with their class's symbol
    may share one."""
    by_drawing = {}
    for code in grains.GRAIN_TYPES:
        by_drawing.setdefault(repr(grains.SYMBOLS[code]), []).append(code)
    shared = sorted(sorted(codes) for codes in by_drawing.values() if len(codes) > 1)
    assert shared == sorted(sorted(pair) for pair in SHARED.items()), shared


def test_every_symbol_stays_inside_its_square():
    """The figure's lane, the picker's icons and the sprite's viewBox all take a
    symbol to fit its square. A stroke reaches past its path, by half its width
    and further at a mitred corner, so each symbol is drawn as the figure draws
    it and no ink may fall outside."""
    import numpy as np
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.offsetbox import AnnotationBbox
    from cryopit import plot
    dpi = 288                                   # 4 px to the point
    side = plot.SYMBOL_PT * dpi / 72            # the square, in px
    n = int(2 * side)                           # the canvas: the square, with room around it
    lo, hi = (n - side) / 2 - 1, (n + side) / 2  # first and last pixel allowed, 1 px of slack
    outside = []
    for code in grains.GRAIN_TYPES:
        fig = Figure(figsize=(n / dpi, n / dpi), dpi=dpi)
        FigureCanvasAgg(fig)
        ax = fig.add_axes((0, 0, 1, 1))
        ax.set_axis_off()
        ax.add_artist(AnnotationBbox(plot._symbol_box(code), (0.5, 0.5), xycoords="axes fraction",
                                     frameon=False, pad=0))
        fig.canvas.draw()
        ink = np.asarray(fig.canvas.buffer_rgba())[..., :3].min(axis=2) < 128
        ys, xs = np.nonzero(ink)
        assert xs.size, f"{code} drew nothing"
        if min(xs.min(), ys.min()) < lo or max(xs.max(), ys.max()) > hi:
            outside.append(code)
    assert not outside, f"symbols drawn past their square: {outside}"


def test_svg_paths_run_y_down():
    """grains.py draws y up, as the figure does; SVG runs y down."""
    assert grains.svg_path([("M", 0, 0.5), ("L", 1, -0.25), ("Z",)]) == "M0 -0.5L1 0.25Z"


def test_the_page_sprite_holds_every_symbol_once():
    """The form inlines grains.svg_sprite() once; the picker draws each row with
    <use href="#g-CODE">."""
    root = ET.fromstring(grains.svg_sprite())
    symbols = root.findall(SVG + "symbol")
    assert [s.get("id") for s in symbols] == ["g-" + c for c in grains.GRAIN_TYPES]
    assert all(s.get("viewBox") == "-1 -1 2 2" for s in symbols)
    assert all(s.findall(SVG + "path") for s in symbols)
    # a <style> in the sprite would restyle every SVG on the page
    assert not list(root.iter(SVG + "style"))


if __name__ == "__main__":
    fns = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    failed = 0
    for fn in fns:
        try:
            fn()
            print(f"PASS {fn.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL {fn.__name__}: {exc}")
    print(f"{len(fns) - failed} passed, {failed} failed")
    if failed:
        raise SystemExit(1)
