"""Build cryopit/static/places.json, the outlines §1's place readout uses.

    python tools/build_places.py <folder with Natural Earth GeoJSON>

The folder holds two files from Natural Earth (public domain), as published
at https://github.com/nvkelso/natural-earth-vector/tree/master/geojson:

    ne_10m_admin_1_states_provinces.geojson   US states, Canadian provinces
    ne_10m_admin_0_countries.geojson          every other country

Each outline is simplified (Douglas-Peucker: 0.02° for states and provinces,
0.05° for countries), islets under about 100 km² are left out, and points are
kept to 0.01°. A ring is stored as the differences between its points, in
0.01°, as zigzag varints in base64: about 200 KB in all. The readout names a
border when a pit is within an outline's tolerance of it (31_place.js).
"""
import base64
import json
import sys
from pathlib import Path

STATE_TOL, COUNTRY_TOL = 0.02, 0.05   # degrees
MIN_AREA = 0.01                       # square degrees, about 100 km² at 45°
SCALE = 100                           # points kept to 0.01°
SHORT = {"United States of America": "United States", "Russian Federation": "Russia"}
OUT = Path(__file__).resolve().parent.parent / "cryopit" / "static" / "places.json"


def simplify(pts, tol):
    """Douglas-Peucker: drop the points within tol of the line they sit on."""
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (x1, y1), (x2, y2) = pts[a], pts[b]
        dx, dy = x2 - x1, y2 - y1
        n = (dx * dx + dy * dy) ** .5
        best, idx = -1.0, -1
        for i in range(a + 1, b):
            x, y = pts[i]
            d = abs(dy * x - dx * y + x2 * y1 - y2 * x1) / n if n else ((x - x1) ** 2 + (y - y1) ** 2) ** .5
            if d > best:
                best, idx = d, i
        if best > tol:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(pts, keep) if k]


def rings(geometry):
    polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    for polygon in polygons:
        yield from polygon


def encode(geometry, tol):
    out = []
    for ring in rings(geometry):
        area = abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:]))) / 2
        if area < MIN_AREA:
            continue
        points, last = [], None
        for x, y in simplify([tuple(p[:2]) for p in ring], tol):
            p = (round(x * SCALE), round(y * SCALE))
            if p != last:
                points.append(p)
                last = p
        if len(points) < 4:
            continue
        buf, px, py = bytearray(), 0, 0
        for x, y in points:
            for v in (x - px, y - py):
                z = v * 2 if v >= 0 else -v * 2 - 1
                while z >= 128:
                    buf.append(z & 127 | 128)
                    z >>= 7
                buf.append(z)
            px, py = x, y
        out.append(base64.b64encode(bytes(buf)).decode())
    return out


def main(folder):
    folder = Path(folder)
    places = []
    states = json.loads((folder / "ne_10m_admin_1_states_provinces.geojson").read_text("utf-8"))
    for f in states["features"]:
        p = f["properties"]
        if p.get("adm0_a3") in ("USA", "CAN") and f["geometry"]:
            country = "United States" if p["adm0_a3"] == "USA" else "Canada"
            places.append({"n": f'{p["name"]}, {country}', "t": STATE_TOL,
                           "r": encode(f["geometry"], STATE_TOL)})
    countries = json.loads((folder / "ne_10m_admin_0_countries.geojson").read_text("utf-8"))
    for f in countries["features"]:
        p = f["properties"]
        if p.get("ADM0_A3") in ("USA", "CAN") or not f["geometry"]:
            continue                     # their states and provinces name them
        places.append({"n": SHORT.get(p["NAME"], p["NAME"]), "t": COUNTRY_TOL,
                       "r": encode(f["geometry"], COUNTRY_TOL)})
    places = [p for p in places if p["r"]]
    OUT.write_text(json.dumps({"source": "Natural Earth 1:10m (public domain), simplified "
                                         "by tools/build_places.py",
                               "scale": SCALE, "places": places},
                              ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"{len(places)} places, {OUT.stat().st_size // 1024} KB: {OUT}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
