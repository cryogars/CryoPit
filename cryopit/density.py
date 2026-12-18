"""Density resolution and derived quantities (bulk density, SWE).

The measured database rows are never rewritten. ``analyze()`` resolves them at
export/plot time using the pit's selected method:

* ``interval_precedence``: historical CryoPit overlap clipping + neighbor-mean gaps.
* ``depth_grid_averaging``: 1 cm center-grid overlap averaging + nearest fill.
* ``interval_averaging``: exact local overlap averaging + neighbor-mean gaps.

All methods extend the nearest available density across uncovered top/bottom
edges, return a full surface-to-ground resolved column when HS is known, and
derive bulk density/SWE by thickness weighting. See docs/DENSITY.md.
"""

EPS = 1e-9

METHOD_INTERVAL_PRECEDENCE = "interval_precedence"
METHOD_DEPTH_GRID_AVERAGING = "depth_grid_averaging"
METHOD_INTERVAL_AVERAGING = "interval_averaging"
DEFAULT_DENSITY_METHOD = METHOD_INTERVAL_PRECEDENCE
DENSITY_METHODS = {
    METHOD_INTERVAL_PRECEDENCE,
    METHOD_DEPTH_GRID_AVERAGING,
    METHOD_INTERVAL_AVERAGING,
}
DEPTH_GRID_DZ_CM = 1.0

# Source tags (also written to the density_gap_filled CSV)
SRC_MEASURED = "measured"
SRC_EXT_BOTTOM = "measured (extended to 0)"
SRC_EXT_TOP = "measured (extended to HS)"
SRC_EXT_BOTH = "measured (extended to HS and 0)"
SRC_CLIPPED = "measured (clipped)"
SRC_NEIGHBOR = "gap-filled (neighbor-mean)"
SRC_OVERLAP = "overlap-averaged"
SRC_NEAREST = "gap-filled (nearest-neighbor)"
SRC_NEAREST_TOP = "gap-filled (nearest-neighbor to HS)"
SRC_NEAREST_BOTTOM = "gap-filled (nearest-neighbor to 0)"


def normalize_method(value):
    """Return a canonical density-resolution method.

    Older pits have no method in ``meta``; those records intentionally retain
    CryoPit's historical interval-precedence behavior.
    """
    if value is None or str(value).strip() == "":
        return DEFAULT_DENSITY_METHOD
    value = str(value).strip()
    if value not in DENSITY_METHODS:
        raise DensityValidationError(f"Unknown density resolution method: {value!r}")
    return value

class DensityValidationError(ValueError):
    """Blocking data problem (e.g. an inverted interval)."""


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None   # NaN -> None


def _validated_intervals(rows, kind_label="Density"):
    """Normalize interval bounds without resolving overlaps."""
    out = []
    for i, r in enumerate(rows or []):
        top, bottom = _num(r.get("top")), _num(r.get("bottom"))
        if top is None or bottom is None:
            continue
        if top <= bottom:
            # Worded as the form's and the server's Archive refusal.
            noun = "Stratigraphy layer" if kind_label == "Stratigraphy" else f"{kind_label} interval"
            text = lambda v: str(int(v)) if v.is_integer() else str(v)
            raise DensityValidationError(
                f"{noun} {text(top)}–{text(bottom)} cm needs a top greater than the bottom.")
        out.append({**r, "top": top, "bottom": bottom,
                    "top0": top, "bottom0": bottom, "clipped": False,
                    "_row_index": i})
    out.sort(key=lambda r: (-r["top"], -r["bottom"], r["_row_index"]))
    return out


def clean_intervals(rows, kind_label="Density"):
    """Sort surface->ground, reject inverted intervals, clip overlaps
    (upper interval wins). Input rows are dicts with top/bottom (+ payload
    keys, preserved). Returns new dicts with added 'clipped' flag and
    original extents kept as top0/bottom0. Rows without both bounds, or
    swallowed whole by an upper interval, are dropped."""
    withbounds = _validated_intervals(rows, kind_label)
    out = []
    for r in withbounds:
        if out and r["top"] > out[-1]["bottom"] + EPS:      # overlaps interval above
            r["top"] = out[-1]["bottom"]
            r["clipped"] = True
            if r["top"] <= r["bottom"] + EPS:
                continue                                     # swallowed whole -> drop
        out.append(r)
    return out


def interval_value(row, profiles=("a", "b", "c")):
    """Mean and half-range of the profile values actually measured on a row.
    Returns (mean, err, n) with mean None when nothing was measured.
    Non-positive values are treated as not-measured (a 0 density is
    physically impossible and must never drag an average down)."""
    vals = [v for v in (_num(row.get(p)) for p in profiles) if v is not None and v > 0]
    if not vals:
        return None, 0.0, 0
    return sum(vals) / len(vals), ((max(vals) - min(vals)) / 2 if len(vals) > 1 else 0.0), len(vals)


def gap_fill(column, hs):
    """Apply the vertical gap-filling rules to a measured column
    [{top,bottom,value,err,source...}] (already cleaned, surface-first).
    Returns the full surface->ground column with source tags."""
    col = [dict(r) for r in column if r.get("value") is not None]
    if not col or not hs or hs <= 0:
        return []
    out = []
    # Top edge: the highest measured interval carries up to the surface,
    # however far that is. See the module docstring for why there is no size
    # limit any more.
    gap_top = hs - col[0]["top"]
    if gap_top > EPS:
        col[0]["top"] = hs
        col[0]["source"] = SRC_EXT_TOP
    # body + middle gaps
    for i, r in enumerate(col):
        out.append(r)
        if i + 1 < len(col):
            gap = r["bottom"] - col[i + 1]["top"]
            if gap > EPS:
                out.append({"top": r["bottom"], "bottom": col[i + 1]["top"],
                            "value": (r["value"] + col[i + 1]["value"]) / 2,
                            "err": 0.0, "source": SRC_NEIGHBOR})
    # bottom edge: mirror of the top
    last = col[-1]
    if last["bottom"] > EPS:
        last["bottom"] = 0.0
        last["source"] = (SRC_EXT_BOTTOM if last["source"] == SRC_MEASURED
                          else SRC_EXT_BOTH if last["source"] == SRC_EXT_TOP
                          else last["source"])
    return out


def _bulk_swe(col):
    """(bulk kg/m3, swe mm) of a full column; None,None when empty."""
    st = sum(r["top"] - r["bottom"] for r in col)
    if st <= EPS:
        return None, None
    srt = sum(r["value"] * (r["top"] - r["bottom"]) for r in col)
    return srt / st, srt / 100.0


def _coverage_length(rows):
    """Exact union length of measured intervals, without double-counting overlaps."""
    spans = sorted(((r["bottom"], r["top"]) for r in rows), key=lambda x: x[0])
    if not spans:
        return 0.0
    total = 0.0
    lo, hi = spans[0]
    for nlo, nhi in spans[1:]:
        if nlo <= hi + EPS:
            hi = max(hi, nhi)
        else:
            total += hi - lo
            lo, hi = nlo, nhi
    return total + hi - lo


def _overall_entries(rows, per_layer=False):
    entries = []
    for r in rows:
        if per_layer:
            value = _num(r.get("layer_density"))
            if value is None or value <= 0:
                continue
            err, n, profs = 0.0, 1, "layer"
            source = SRC_MEASURED + " (per-layer)"
        else:
            value, err, n = interval_value(r)
            if value is None:
                continue
            profs = "+".join(lbl for key, lbl in (("a", "A"), ("b", "B"), ("c", "Extra"))
                             if _num(r.get(key)) is not None and _num(r.get(key)) > 0)
            source = SRC_MEASURED
        entries.append({
            "top": r["top"], "bottom": r["bottom"], "value": value,
            "err": err, "n": n, "profs": profs, "source": source,
            "row_id": r.get("_row_index"),
        })
    return entries


def _profile_entries(rows, key):
    entries = []
    for r in rows:
        value = _num(r.get(key))
        if value is None or value <= 0:
            continue
        entries.append({
            "top": r["top"], "bottom": r["bottom"], "value": value,
            "err": 0.0, "n": 1, "profs": key.upper(),
            "source": SRC_MEASURED, "row_id": r.get("_row_index"),
        })
    return entries


def _edge_extended_source(source, edge):
    """Describe an exact/grid edge extension without hiding prior provenance."""
    # a row already stretched to HS and now also to 0: one combined label,
    # not "measured (extended to HS) (extended to 0)"
    if edge == "bottom" and source.endswith("extended to HS)"):
        return source[:-1] + " and 0)"
    if source == SRC_MEASURED:
        return SRC_EXT_TOP if edge == "top" else SRC_EXT_BOTTOM
    if source == SRC_MEASURED + " (per-layer)":
        return f"measured (per-layer; extended to {'HS' if edge == 'top' else '0'})"
    return f"{source} (extended to {'HS' if edge == 'top' else '0'})"


def _gap_fill_neighbor_exact(column, hs):
    """Neighbor-mean gap fill for non-precedence exact interval methods."""
    col = [dict(r) for r in column if r.get("value") is not None]
    if not col or not hs or hs <= 0:
        return []
    out = []
    if hs - col[0]["top"] > EPS:
        col[0]["meas_top"] = col[0].get("meas_top", col[0]["top"])
        col[0]["meas_bottom"] = col[0].get("meas_bottom", col[0]["bottom"])
        col[0]["top"] = hs
        col[0]["source"] = _edge_extended_source(col[0]["source"], "top")
    for i, r in enumerate(col):
        out.append(r)
        if i + 1 < len(col):
            gap = r["bottom"] - col[i + 1]["top"]
            if gap > EPS:
                out.append({
                    "top": r["bottom"], "bottom": col[i + 1]["top"],
                    "value": (r["value"] + col[i + 1]["value"]) / 2,
                    "err": 0.0, "n": 0, "profs": "",
                    "source": SRC_NEIGHBOR,
                })
    last = col[-1]
    if last["bottom"] > EPS:
        last["meas_top"] = last.get("meas_top", last["top"])
        last["meas_bottom"] = last.get("meas_bottom", last["bottom"])
        last["bottom"] = 0.0
        last["source"] = _edge_extended_source(last["source"], "bottom")
    return out


def _interval_average_measured(entries):
    """Resolve overlaps exactly by splitting at every observed boundary."""
    if not entries:
        return []
    bounds = sorted({x for r in entries for x in (r["top"], r["bottom"])}, reverse=True)
    out = []
    for top, bottom in zip(bounds, bounds[1:]):
        if top - bottom <= EPS:
            continue
        covers = [r for r in entries
                  if r["top"] >= top - EPS and r["bottom"] <= bottom + EPS]
        if not covers:
            continue
        values = [r["value"] for r in covers]
        overlap = len(covers) > 1
        source = SRC_OVERLAP if overlap else covers[0]["source"]
        if overlap and all("per-layer" in r.get("source", "") for r in covers):
            source += " (per-layer)"
        profs = []
        for r in covers:
            for part in (r.get("profs") or "").split("+"):
                if part and part not in profs:
                    profs.append(part)
        err = ((max(values) - min(values)) / 2.0) if overlap else covers[0].get("err", 0.0)
        out.append({
            "top": top, "bottom": bottom, "value": sum(values) / len(values),
            "err": err, "n": len(covers) if overlap else covers[0].get("n", 1),
            "profs": "+".join(profs), "source": source,
            "meas_top": top, "meas_bottom": bottom,
            "_signature": tuple(r.get("row_id") for r in covers),
        })
    return out


def _grid_edges(hs, dz):
    """Regular dz cells from ground to HS, with a final partial cell if needed."""
    if hs is None or hs <= 0:
        return []
    n = int(hs // dz)
    edges = [i * dz for i in range(n + 1)]
    if not edges:
        edges = [0.0]
    if hs - edges[-1] > EPS:
        edges.append(hs)
    elif abs(hs - edges[-1]) <= EPS:
        edges[-1] = hs
    return edges


def _compress_grid_cells(cells):
    """Turn resolved grid cells back into CryoPit's interval-table representation."""
    if not cells:
        return []
    # Work surface -> ground. Do not merge across provenance/signature boundaries.
    rows = list(reversed(cells))
    out = []
    for c in rows:
        key = (c["source"], c.get("_signature"), round(c["value"], 12),
               round(c.get("err", 0.0), 12), c.get("profs", ""))
        if out and out[-1]["_key"] == key and abs(out[-1]["bottom"] - c["top"]) <= EPS:
            out[-1]["bottom"] = c["bottom"]
            if out[-1].get("meas_bottom") is not None and c.get("meas_bottom") is not None:
                out[-1]["meas_bottom"] = c["meas_bottom"]
            continue
        row = dict(c)
        row["_key"] = key
        out.append(row)
    for r in out:
        r.pop("_key", None)
        r.pop("_signature", None)
    return out


def _refined_grid_edges(entries, hs, dz):
    """The 1 cm grid, refined so that no cell straddles a boundary.

    Every sample's top and bottom becomes a cell edge, and so does the midpoint
    of every unmeasured gap between samples. A cell is then either wholly
    inside or wholly outside each sample, so testing its centre is exact:

    * a sample thinner than a cell (an ice lens, a 70.6-70.9 cm cut) counts at
      its true thickness. On the plain grid it was ignored when it missed every
      cell centre (a pit of only such samples got no bulk density or SWE) and
      stretched to a full 1 cm when it hit one;
    * fractional boundaries are kept (10.3-12.9 stayed 10-13 before);
    * a gap is split exactly halfway between its two neighbours. Before, its
      middle cell was a tie and went to the lower sample.

    With whole-centimetre samples and gaps of even length, the refinement adds
    nothing and the result is the plain grid's.
    """
    edges = list(_grid_edges(hs, dz))
    spans = sorted((max(0.0, r["bottom"]), min(hs, r["top"])) for r in entries
                   if min(hs, r["top"]) - max(0.0, r["bottom"]) > EPS)
    for lo, hi in spans:
        edges += [lo, hi]
    merged = []
    for lo, hi in spans:
        if merged and lo <= merged[-1][1] + EPS:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    for (_, below_top), (above_bottom, _) in zip(merged, merged[1:]):
        edges.append((below_top + above_bottom) / 2.0)
    out = []
    for e in sorted(e for e in edges if -EPS <= e <= hs + EPS):
        if not out or e - out[-1] > EPS:
            out.append(e)
    return out


def _depth_grid_column(entries, hs, dz=DEPTH_GRID_DZ_CM):
    """Depth-grid averaging: overlap averaging per cell + nearest-neighbor fill.

    The grid is refined at every sample boundary and gap midpoint (see
    _refined_grid_edges), so results are exact rather than rounded to 1 cm.
    CryoPit stores/exports interval rows, so the resolved cells are compressed
    back to contiguous intervals after the grid calculation.
    """
    if not entries or not hs or hs <= 0:
        return []
    edges = _refined_grid_edges(entries, hs, dz)
    cells = []
    for bottom, top in zip(edges, edges[1:]):
        z = (top + bottom) / 2.0
        covers = [r for r in entries if z >= r["bottom"] and z < r["top"]]
        if covers:
            values = [r["value"] for r in covers]
            overlap = len(covers) > 1
            source = SRC_OVERLAP if overlap else covers[0]["source"]
            if overlap and all("per-layer" in r.get("source", "") for r in covers):
                source += " (per-layer)"
            profs = []
            for r in covers:
                for part in (r.get("profs") or "").split("+"):
                    if part and part not in profs:
                        profs.append(part)
            cells.append({
                "top": top, "bottom": bottom, "value": sum(values) / len(values),
                "err": ((max(values) - min(values)) / 2.0) if overlap else covers[0].get("err", 0.0),
                "n": len(covers) if overlap else covers[0].get("n", 1),
                "profs": "+".join(profs), "source": source,
                "meas_top": top, "meas_bottom": bottom,
                "_signature": ("measured", tuple(r.get("row_id") for r in covers)),
                "_center": z,
            })
        else:
            cells.append({"top": top, "bottom": bottom, "value": None, "_center": z})

    good = [i for i, c in enumerate(cells) if c.get("value") is not None]
    if not good:
        return []
    first, last = good[0], good[-1]
    for i, c in enumerate(cells):
        if c.get("value") is not None:
            continue
        # nearest populated cell, measured from this cell's centre to the
        # nearest EDGE of the populated cell, so a thin populated cell is not
        # treated as farther away than it is. Gap midpoints are cell edges,
        # so no interior cell is ever a tie; the index breaks any other tie.
        z = c["_center"]
        j = min(good, key=lambda k: (max(0.0, cells[k]["bottom"] - z, z - cells[k]["top"]), k))
        src_cell = cells[j]
        if i < first:
            source = SRC_NEAREST_BOTTOM
        elif i > last:
            source = SRC_NEAREST_TOP
        else:
            source = SRC_NEAREST
        c.update({
            "value": src_cell["value"], "err": 0.0, "n": 0, "profs": "",
            "source": source, "_signature": ("filled", j, source),
        })
    for c in cells:
        c.pop("_center", None)
    return _compress_grid_cells(cells)


def _resolve_alternative(entries, hs, method):
    if method == METHOD_INTERVAL_AVERAGING:
        return _gap_fill_neighbor_exact(_interval_average_measured(entries), hs)
    if method == METHOD_DEPTH_GRID_AVERAGING:
        return _depth_grid_column(entries, hs)
    raise DensityValidationError(f"Unsupported density resolution method: {method!r}")


def _analyze_interval_precedence(density_rows, hs, layer_rows=None):
    """Historical CryoPit method, kept byte-for-byte in behavior as the default."""
    hs = _num(hs)
    cleaned = clean_intervals(density_rows)
    if hs is None or hs <= 0:
        hs = cleaned[0]["top"] if cleaned else None
    column = []
    for r in cleaned:
        mean, err, n = interval_value(r)
        if mean is None:
            continue
        profs = "+".join(lbl for key, lbl in (("a", "A"), ("b", "B"), ("c", "Extra"))
                         if _num(r.get(key)) is not None and _num(r.get(key)) > 0)
        column.append({"top": r["top"], "bottom": r["bottom"], "value": mean,
                       "meas_top": r["top"], "meas_bottom": r["bottom"],
                       "err": err, "n": n, "profs": profs,
                       "a": _num(r.get("a")), "b": _num(r.get("b")), "c": _num(r.get("c")),
                       "source": SRC_CLIPPED if r["clipped"] else SRC_MEASURED})
    layer_fallback = False
    if not column and layer_rows:
        lrows = [r for r in layer_rows
                 if _num(r.get("layer_density")) is not None
                 and _num(r.get("layer_density")) > 0]
        if lrows:
            lcleaned = clean_intervals(lrows, "Stratigraphy")
            for r in lcleaned:
                v = _num(r.get("layer_density"))
                if v is None or v <= 0:
                    continue
                column.append({"top": r["top"], "bottom": r["bottom"], "value": v,
                               "meas_top": r["top"], "meas_bottom": r["bottom"],
                               "err": 0.0, "n": 1, "profs": "layer", "a": None, "b": None, "c": None,
                               "source": SRC_MEASURED + " (per-layer)"})
            layer_fallback = bool(column)
    filled = gap_fill(column, hs) if hs else []
    bulk, swe = _bulk_swe(filled)

    profiles = {}
    coverage = {}
    for key, label in (("a", "A"), ("b", "B"), ("c", "Extra")):
        prof = [{"top": r["top"], "bottom": r["bottom"], "value": _num(r.get(key)),
                 "err": 0.0, "source": SRC_CLIPPED if r["clipped"] else SRC_MEASURED}
                for r in cleaned
                if _num(r.get(key)) is not None and _num(r.get(key)) > 0]
        cov = (sum(p["top"] - p["bottom"] for p in prof) / hs * 100.0) if (hs and prof) else 0.0
        coverage[label] = round(cov, 1)
        if not prof:
            continue
        pf = gap_fill(prof, hs) if hs else []
        pb, ps = _bulk_swe(pf)
        profiles[label] = {"bulk": pb, "swe": ps, "coverage_pct": round(cov, 1),
                           "column": pf}
    return {"column": filled, "bulk": bulk, "swe": swe,
            "profiles": profiles, "coverage": coverage, "hs": hs,
            "layer_fallback": layer_fallback, "method": METHOD_INTERVAL_PRECEDENCE}


def _analyze_alternative(density_rows, hs, layer_rows, method):
    hs = _num(hs)
    validated = _validated_intervals(density_rows)
    if hs is None or hs <= 0:
        hs = validated[0]["top"] if validated else None
    entries = _overall_entries(validated)
    layer_fallback = False
    if not entries and layer_rows:
        lrows = [r for r in _validated_intervals(layer_rows, "Stratigraphy")
                 if _num(r.get("layer_density")) is not None and _num(r.get("layer_density")) > 0]
        if lrows:
            entries = _overall_entries(lrows, per_layer=True)
            layer_fallback = bool(entries)
    filled = _resolve_alternative(entries, hs, method) if hs else []
    bulk, swe = _bulk_swe(filled)

    profiles = {}
    coverage = {}
    for key, label in (("a", "A"), ("b", "B"), ("c", "Extra")):
        prof_entries = _profile_entries(validated, key)
        cov = (_coverage_length(prof_entries) / hs * 100.0) if (hs and prof_entries) else 0.0
        coverage[label] = round(cov, 1)
        if not prof_entries:
            continue
        pf = _resolve_alternative(prof_entries, hs, method) if hs else []
        pb, ps = _bulk_swe(pf)
        profiles[label] = {"bulk": pb, "swe": ps, "coverage_pct": round(cov, 1),
                           "column": pf}
    return {"column": filled, "bulk": bulk, "swe": swe,
            "profiles": profiles, "coverage": coverage, "hs": hs,
            "layer_fallback": layer_fallback, "method": method,
            "grid_spacing_cm": DEPTH_GRID_DZ_CM if method == METHOD_DEPTH_GRID_AVERAGING else None}


def analyze(density_rows, hs, layer_rows=None, method=None):
    """Resolve density geometry/gaps and return bulk density/SWE.

    ``method`` is one of ``interval_precedence`` (historical default),
    ``depth_grid_averaging`` (1 cm center grid + nearest-neighbor fill), or
    ``interval_averaging`` (exact local overlap averaging + neighbor-mean gaps).
    """
    method = normalize_method(method)
    if method == METHOD_INTERVAL_PRECEDENCE:
        return _analyze_interval_precedence(density_rows, hs, layer_rows)
    return _analyze_alternative(density_rows, hs, layer_rows, method)


def column_value_over(column, top, bottom):
    """Thickness-weighted value of a filled column over [bottom, top] — used
    to write per-profile gap-filled cells into the union table's rows (each
    profile's filled column has its own boundaries, so union rows are
    evaluated as overlap-weighted averages; usually constant over the row)."""
    num = den = 0.0
    for r in column:
        ov = min(top, r["top"]) - max(bottom, r["bottom"])
        if ov > EPS:
            num += r["value"] * ov
            den += ov
    return (num / den) if den > EPS else None
