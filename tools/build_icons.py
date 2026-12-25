"""Draw the app icons from the logo: python tools/build_icons.py

Writes cryopit/static/icon-<size>.png. An iPhone shows the 180 px one when
CryoPit is added to its Home Screen; the others are for Android and desktops
(cryopit/static/app.webmanifest). Run it again when logo.svg changes.
"""
import re
from pathlib import Path

from PIL import Image, ImageDraw

STATIC = Path(__file__).resolve().parent.parent / "cryopit" / "static"
SIZES = (180, 192, 512)
TOP, BOTTOM = (58, 143, 240), (22, 92, 184)   # around --acc, lighter above
SHARE = 0.62    # of the icon's width; within the circle Android may cut to
FINE = 4        # drawn this much larger, then reduced, for smooth edges


def _shapes(svg, tag):
    return [{k: float(v) for k, v in re.findall(r'([\w-]+)="([-\d.]+)"', shape)}
            for shape in re.findall(rf"<{tag} [^>]*>", svg)]


def draw(size):
    svg = (STATIC / "logo.svg").read_text(encoding="utf-8")
    left, _, width, _ = map(float, re.search(r'viewBox="([^"]+)"', svg)[1].split())
    stroke = float(re.search(r'stroke-width="([\d.]+)"', svg)[1])
    n = size * FINE
    unit = n * SHARE / width
    edge = (n - n * SHARE) / 2 - left * unit
    column = Image.new("RGB", (1, n))
    for y in range(n):
        column.putpixel((0, y), tuple(round(a + (b - a) * y / (n - 1)) for a, b in zip(TOP, BOTTOM)))
    icon = column.resize((n, n))
    pen = ImageDraw.Draw(icon)
    for line in _shapes(svg, "line"):
        pen.line([edge + line[k] * unit for k in ("x1", "y1", "x2", "y2")],
                 fill="white", width=round(stroke * unit))
    for dot in _shapes(svg, "circle"):
        x, y, r = edge + dot["cx"] * unit, edge + dot["cy"] * unit, dot["r"] * unit
        pen.ellipse([x - r, y - r, x + r, y + r], fill="white")
    return icon.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    for size in SIZES:
        path = STATIC / f"icon-{size}.png"
        draw(size).save(path, optimize=True)
        print(path.name, path.stat().st_size, "bytes")
