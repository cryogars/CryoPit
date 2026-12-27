"""CryoPit density-rule tests (docs/DENSITY.md). Plain asserts, no
test framework needed:  python3 tests/test_density.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from cryopit.export import export_from_payload
from cryopit.density import (
    DENSITY_METHODS, METHOD_DEPTH_GRID_AVERAGING,
    METHOD_INTERVAL_PRECEDENCE, SRC_CLIPPED, DensityValidationError, analyze,
    column_value_over,
)

MEAS = [{"top": 88, "bottom": 78, "a": 180, "b": 184},
        {"top": 78, "bottom": 68, "a": 222, "b": 228, "c": 225},
        {"top": 58, "bottom": 48, "a": 275, "b": 281},
        {"top": 48, "bottom": 38, "a": 296, "b": 302},
        {"top": 38, "bottom": 28, "a": 312, "b": 318, "c": 315},
        {"top": 28, "bottom": 15, "a": 330, "b": 336}]


def test_three_gap_types():
    r = analyze(MEAS, 95)
    col = r["column"]
    # top gap: nearest edge interval extends to the surface, measured extent kept
    assert col[0]["top"] == 95 and col[0]["meas_top"] == 88
    assert "extended to HS" in col[0]["source"]
    # middle gap 68-58: mean of neighbours
    mid = [x for x in col if x["source"].startswith("gap-filled")][0]
    assert (mid["top"], mid["bottom"]) == (68, 58)
    assert abs(mid["value"] - (225 + 278) / 2) < 1e-9
    # bottom gap: nearest edge interval extends to ground
    assert col[-1]["bottom"] == 0 and col[-1]["meas_bottom"] == 15
    assert "extended to 0" in col[-1]["source"]
    # the filled column tiles the full HS
    assert abs(sum(x["top"] - x["bottom"] for x in col) - 95) < 1e-9
    # per-profile derivations exist for measured profiles, coverage reported
    assert set(r["profiles"]) == {"A", "B", "Extra"}
    assert r["coverage"]["A"] == r["coverage"]["B"] == 66.3
    # each profile exposes its filled column, and it reproduces its bulk
    for lbl, p in r["profiles"].items():
        col = p["column"]
        st = sum(x["top"] - x["bottom"] for x in col)
        assert abs(st - 95) < 1e-9, f"{lbl} column does not tile HS"
        wm = sum(x["value"] * (x["top"] - x["bottom"]) for x in col) / st
        assert abs(wm - p["bulk"]) < 1e-9, f"{lbl} bulk not reproducible"


def test_interval_mean_is_measured_only():
    r = analyze(MEAS, 95)
    row = [x for x in r["column"] if x.get("meas_top") == 78][0]
    assert abs(row["value"] - (222 + 228 + 225) / 3) < 1e-9   # all three measured
    row = [x for x in r["column"] if x.get("meas_top") == 58][0]
    assert abs(row["value"] - (275 + 281) / 2) < 1e-9         # A/B only — no invented C


def test_large_edge_gap_carries_the_nearest_measurement():
    """An edge gap carries the nearest measured interval, however large.

    The nearest interval is used regardless of distance; edge gaps are never
    replaced with a whole-pit weighted mean."""
    r = analyze([{"top": 100, "bottom": 60, "a": 200},
                 {"top": 60, "bottom": 40, "a": 300}], 100)
    last = r["column"][-1]
    assert last["source"] == "measured (extended to 0)", last["source"]
    assert (last["top"], last["bottom"]) == (60, 0), (last["top"], last["bottom"])
    assert abs(last["value"] - 300) < 1e-9, "it carries its OWN value, not a mean"

    # and the same at the top, where the old rule was most misleading
    r2 = analyze([{"top": 40, "bottom": 20, "a": 300}], 100)
    first = r2["column"][0]
    # the only row is stretched both up to HS and down to 0, and says so
    # (it used to say only "extended to HS")
    assert first["source"] == "measured (extended to HS and 0)", first["source"]
    assert (first["top"], first["bottom"]) == (100, 0)


def test_overlap_clips_upper_wins():
    r = analyze([{"top": 20, "bottom": 10, "a": 300},
                 {"top": 13, "bottom": 0, "a": 350}], 20)
    c = r["column"]
    assert (c[1]["top"], c[1]["bottom"]) == (10, 0) and "clipped" in c[1]["source"]


def test_swallowed_interval_dropped():
    r = analyze([{"top": 20, "bottom": 10, "a": 300},
                 {"top": 18, "bottom": 12, "a": 350}], 20)
    assert len([x for x in r["column"] if x["source"].startswith("measured")]) == 1


def test_inverted_interval_blocks():
    try:
        analyze([{"top": 10, "bottom": 20, "a": 300}], 30)
    except DensityValidationError:
        return
    raise AssertionError("inverted interval was accepted")


def test_each_profile_is_resolved_from_its_own_readings():
    # An Extra cut across the A+B boundary at 50 cm. The pit's column follows
    # the method (with interval precedence the cut wins 50-45, since it starts
    # higher), but A's column, coverage and bulk come from A's readings alone:
    # A measured 260 over 50-40, and it keeps it.
    rows = [{"top": 60, "bottom": 50, "a": 244, "b": 245},
            {"top": 55, "bottom": 45, "c": 262},
            {"top": 50, "bottom": 40, "a": 260, "b": 260}]
    a_alone = [{"top": x["top"], "bottom": x["bottom"], "a": x["a"]} for x in rows if "a" in x]
    for method in (METHOD_INTERVAL_PRECEDENCE, METHOD_DEPTH_GRID_AVERAGING):
        r = analyze(rows, 60, method=method)
        alone = analyze(a_alone, 60, method=method)
        assert r["coverage"] == {"A": 33.3, "B": 33.3, "Extra": 16.7}, (method, r["coverage"])
        a = r["profiles"]["A"]
        assert column_value_over(a["column"], 50, 45) == 260, method
        assert abs(a["bulk"] - alone["profiles"]["A"]["bulk"]) < 1e-9, method
        assert r["profiles"]["Extra"]["coverage_pct"] == 16.7, method
    pit = analyze(rows, 60, method=METHOD_INTERVAL_PRECEDENCE)["column"]
    assert [(x["top"], x["bottom"], x["value"]) for x in pit] == [
        (60, 50, 244.5), (50, 45, 262), (45, 0, 260)], pit


def test_absent_profile_skipped():
    r = analyze([{"top": 20, "bottom": 0, "a": 300}], 20)
    assert "B" not in r["profiles"] and r["coverage"]["B"] == 0.0


def test_layer_fallback_when_no_intervals():
    r = analyze([], 90, [{"top": 90, "bottom": 50, "layer_density": 220},
                         {"top": 50, "bottom": 0, "layer_density": 330}])
    assert r["layer_fallback"] is True
    assert all("per-layer" in x["source"] for x in r["column"]
               if x["source"].startswith("measured"))
    assert abs(r["bulk"] - (220 * 40 + 330 * 50) / 90) < 1e-9


def test_interval_density_beats_layers():
    r = analyze([{"top": 90, "bottom": 0, "a": 300}], 90,
                [{"top": 90, "bottom": 0, "layer_density": 999}])
    assert r["layer_fallback"] is False and abs(r["bulk"] - 300) < 1e-9


def test_three_resolution_methods_canonical_overlap_and_gap():
    rows = [{"top": 100, "bottom": 70, "a": 200},
            {"top": 80, "bottom": 50, "a": 300},
            {"top": 40, "bottom": 20, "a": 400}]

    current = analyze(rows, 100, method=METHOD_INTERVAL_PRECEDENCE)
    assert abs(current["bulk"] - 315) < 1e-9
    assert [(r["top"], r["bottom"], r["value"]) for r in current["column"]] == [
        (100.0, 70.0, 200.0), (70.0, 50.0, 300.0),
        (50.0, 40.0, 350.0), (40.0, 0.0, 400.0)]

    grid = analyze(rows, 100, method=METHOD_DEPTH_GRID_AVERAGING)
    assert abs(grid["bulk"] - 320) < 1e-9
    assert grid["grid_spacing_cm"] == 1.0
    assert [(r["top"], r["bottom"], r["value"], r["source"]) for r in grid["column"]] == [
        (100.0, 80.0, 200.0, "measured"),
        (80.0, 70.0, 250.0, "overlap-averaged"),
        (70.0, 50.0, 300.0, "measured"),
        (50.0, 45.0, 300.0, "gap-filled (nearest-neighbor)"),
        (45.0, 40.0, 400.0, "gap-filled (nearest-neighbor)"),
        (40.0, 20.0, 400.0, "measured"),
        (20.0, 0.0, 400.0, "gap-filled (nearest-neighbor to 0)"),
    ]


def test_interval_averaging_is_gone():
    # Two methods: interval precedence and the depth grid. A pit naming the
    # removed one is refused, not resolved some other way.
    assert DENSITY_METHODS == {METHOD_INTERVAL_PRECEDENCE, METHOD_DEPTH_GRID_AVERAGING}
    # Nor is a missing one: a pit always names its method.
    for bad in ("interval_averaging", None, ""):
        try:
            analyze([{"top": 50, "bottom": 0, "a": 300}], 50, method=bad)
        except DensityValidationError:
            pass
        else:
            raise AssertionError(f"{bad!r} was accepted")


def test_clean_regular_profile_agrees_across_methods():
    rows = [{"top": 100, "bottom": 50, "a": 200, "b": 220},
            {"top": 50, "bottom": 0, "a": 400, "b": 420}]
    values = [analyze(rows, 100, method=m)["bulk"] for m in
              (METHOD_INTERVAL_PRECEDENCE, METHOD_DEPTH_GRID_AVERAGING)]
    assert all(abs(v - 310) < 1e-9 for v in values), values


def test_depth_grid_fractional_hs_still_tiles_full_column():
    r = analyze([{"top": 100.5, "bottom": 0, "a": 300}], 100.5,
                method=METHOD_DEPTH_GRID_AVERAGING)
    assert abs(sum(x["top"] - x["bottom"] for x in r["column"]) - 100.5) < 1e-9
    assert abs(r["bulk"] - 300) < 1e-9


def test_unknown_density_method_blocks():
    try:
        analyze([{"top": 10, "bottom": 0, "a": 300}], 10, method="mystery")
    except DensityValidationError:
        return
    raise AssertionError("unknown density resolution method was accepted")


def _canonical_payload(method):
    return {
        "meta": {"pit_id": "DENSITY-METHOD", "campaign": "WY2026",
                 "date": "2026-02-10", "total_depth": 100,
                 "density_resolution_method": method},
        "density": [{"top": 100, "bottom": 70, "a": 200, "b": None, "c": None},
                    {"top": 80, "bottom": 50, "a": 300, "b": None, "c": None},
                    {"top": 40, "bottom": 20, "a": 400, "b": None, "c": None}],
        "stratigraphy": [], "temperature": [], "lwc": [], "ssa": [],
        "weather": {}, "ground": {}, "instruments": [], "ssa_calibration": {},
    }


def test_gap_filled_csv_records_method_and_interval_representation():
    csvs = export_from_payload(_canonical_payload(METHOD_DEPTH_GRID_AVERAGING))
    gap = next(text for name, text in csvs.items() if "density_gap_filled" in name)

    assert "# Density Resolution Method,depth_grid_averaging" in gap
    assert "# Density Grid Spacing (cm),1\r\n" in gap
    assert "# Derived Bulk Density (kg/m3),320.0" in gap
    assert "# Derived SWE (mm),320.0" in gap
    # Grid cells are compressed back into interval rows rather than exported as
    # one row per centimeter. Provenance boundaries remain distinct.
    assert "50,45,300.0,300.0,gap-filled (nearest-neighbor)" in gap
    assert "45,40,400.0,400.0,gap-filled (nearest-neighbor)" in gap

    prec = export_from_payload(_canonical_payload(METHOD_INTERVAL_PRECEDENCE))
    prec_gap = next(text for name, text in prec.items() if "density_gap_filled" in name)
    assert "# Density Resolution Method,interval_precedence" in prec_gap
    assert "50,40,350.0,350.0,gap-filled (neighbor-mean)" in prec_gap
    assert "# Density Grid Spacing" not in prec_gap



def _grid(rows, hs):
    return analyze(rows, hs, method="depth_grid_averaging")


def test_depth_grid_keeps_samples_thinner_than_a_cell():
    """Samples that miss every 1 cm cell centre used to be ignored; a pit made
    only of them got no bulk density or SWE at all."""
    r = _grid([{"top": 70.9, "bottom": 70.6, "a": 300},
               {"top": 30.9, "bottom": 30.6, "a": 400}], 100)
    assert r["bulk"] is not None and abs(r["bulk"] - 350.75) < 1e-9, r["bulk"]
    measured = [(c["top"], c["bottom"]) for c in r["column"] if c["source"] == "measured"]
    assert measured == [(70.9, 70.6), (30.9, 30.6)], measured
    # the gap between them splits exactly halfway, at 50.75
    assert any(abs(c["bottom"] - 50.75) < 1e-9 for c in r["column"]), r["column"]


def test_depth_grid_counts_a_thin_lens_at_its_true_thickness():
    """A 0.6 cm ice lens was stretched to a full 1 cm cell (bulk 281.5). It now
    counts as 0.6 cm, and its 0.2 cm gaps either side split halfway."""
    rows = [{"top": 100, "bottom": 51, "a": 250},
            {"top": 50.8, "bottom": 50.2, "a": 900},
            {"top": 50, "bottom": 0, "a": 300}]
    r = _grid(rows, 100)
    lens = [c for c in r["column"] if c["value"] == 900 and c["source"] == "measured"]
    assert [(c["top"], c["bottom"]) for c in lens] == [(50.8, 50.2)], lens
    expected = (250 * 49.1 + 900 * 0.8 + 300 * 50.1) / 100   # 0.6 lens + half of each gap
    assert abs(r["bulk"] - expected) < 1e-9, (r["bulk"], expected)


def test_depth_grid_keeps_fractional_boundaries():
    r = _grid([{"top": 12.9, "bottom": 10.3, "a": 300}], 13)
    measured = [(c["top"], c["bottom"]) for c in r["column"] if c["source"] == "measured"]
    assert measured == [(12.9, 10.3)], measured        # was 13-10


def test_depth_grid_splits_an_odd_gap_exactly_halfway():
    """A 5 cm gap used to split 2/3 cm, its middle cell a tie that went to the
    lower sample. It now splits 2.5/2.5, like the gap's true midpoint."""
    r = _grid([{"top": 100, "bottom": 55, "a": 200}, {"top": 50, "bottom": 0, "a": 400}], 100)
    fills = [(c["top"], c["bottom"], c["value"]) for c in r["column"]
             if c["source"] == "gap-filled (nearest-neighbor)"]
    assert fills == [(55, 52.5, 200), (52.5, 50, 400)], fills
    assert abs(r["bulk"] - 305.0) < 1e-9, r["bulk"]


def test_depth_grid_whole_centimetre_pits_without_gaps_are_unchanged():
    """With whole-centimetre samples and no interior gap the refinement adds no
    edges, so the result is the plain 1 cm grid's: every cell is one sample,
    an overlap average, or an edge fill."""
    rows = [{"top": 90, "bottom": 70, "a": 200}, {"top": 75, "bottom": 40, "a": 300, "b": 320},
            {"top": 40, "bottom": 10, "a": 410}]
    r = _grid(rows, 100)
    assert all(float(c["top"]).is_integer() and float(c["bottom"]).is_integer()
               for c in r["column"]), r["column"]
    # 10 cm extension at 200, 15 at 200, 5 overlap at 255, 30 at 310, 30+10 at 410
    expected = (200 * 25 + 255 * 5 + 310 * 30 + 410 * 40) / 100
    assert abs(r["bulk"] - expected) < 1e-9, (r["bulk"], expected)


def test_single_interval_stretched_both_ways_has_one_label():
    for method in ("interval_precedence",):
        col = analyze([{"top": 40, "bottom": 20, "a": 300}], 100, method=method)["column"]
        assert [c["source"] for c in col] == ["measured (extended to HS and 0)"], (method, col)


def test_density_above_the_surface_counts_from_the_total_depth_down():
    """A top may sit up to 10 cm above the total depth (an uneven surface).
    Bulk density, SWE and coverage describe the pit from its recorded depth
    down, so the part above is cut off, by both methods."""
    rows = [{"top": 108, "bottom": 98, "a": 300}, {"top": 98, "bottom": 0, "a": 250}]
    for method in (METHOD_INTERVAL_PRECEDENCE, METHOD_DEPTH_GRID_AVERAGING):
        r = analyze(rows, 100, method=method)
        assert max(c["top"] for c in r["column"]) == 100, (method, r["column"])
        # 2 cm at 300 and 98 cm at 250: 25 100 kg/m3·cm over the 100 cm pit
        assert abs(r["swe"] - 251.0) < 1e-9, (method, r["swe"])
        assert abs(r["bulk"] - 251.0) < 1e-9, (method, r["bulk"])
        assert r["coverage"]["A"] == 100.0, (method, r["coverage"])
    top = analyze(rows, 100)["column"][0]
    assert top["source"] == SRC_CLIPPED and top["meas_top"] == 100, top


def test_without_a_total_depth_the_highest_cut_or_layer_is_the_surface():
    """The figure took the layers' top, or 100 cm; the CSV the cuts'. One pit had
    SWE 230 mm in the one and 130 mm in the other. And layer densities alone
    gave no SWE at all."""
    cuts = [{"top": 50, "bottom": 0, "a": 260}]
    layers = [{"top": 60, "bottom": 20, "gtype": "RG"}, {"top": 20, "bottom": 0, "gtype": "FC"}]
    for method in ("interval_precedence", "depth_grid_averaging"):
        for missing in (None, "", 0):
            for rows, strat, hs in ((cuts, [], 50), (cuts, layers, 60), (cuts, [{"top": 45, "bottom": 0}], 50),
                                    ([{"top": 55, "bottom": 50}, *cuts], [], 55)):     # a cut not measured yet
                got, same = analyze(rows, missing, strat, method=method), analyze(rows, hs, strat, method=method)
                assert (got["hs"], got["bulk"], got["swe"]) == (hs, same["bulk"], same["swe"]), (method, hs, got)
                assert got["column"] == same["column"]
        weighed = [{**r, "layer_density": d} for r, d in zip(layers, (240, 300))]
        got = analyze([], None, weighed, method=method)
        assert (got["hs"], got["bulk"], got["swe"], got["layer_fallback"]) == (60, 260, 156, True), got
        assert analyze([], None, [], method=method)["swe"] is None


def test_an_interval_wholly_above_the_surface_drops_out():
    rows = [{"top": 108, "bottom": 102, "a": 900}, {"top": 100, "bottom": 0, "a": 250}]
    for method in (METHOD_INTERVAL_PRECEDENCE, METHOD_DEPTH_GRID_AVERAGING):
        r = analyze(rows, 100, method=method)
        assert abs(r["bulk"] - 250) < 1e-9 and abs(r["swe"] - 250) < 1e-9, (method, r)
        assert r["coverage"]["A"] == 100.0, (method, r["coverage"])


def test_the_interval_that_started_higher_wins_the_overlap_at_the_surface():
    """Precedence runs before the cut at the surface. Cut first, 106–99 and
    102–99.5 would both start at 100, and the tie would go to the wrong one."""
    rows = [{"top": 106, "bottom": 99, "a": 200}, {"top": 102, "bottom": 99.5, "a": 400},
            {"top": 99, "bottom": 0, "a": 300}]
    col = analyze(rows, 100)["column"]
    assert [(c["top"], c["bottom"], c["value"]) for c in col] == [(100, 99, 200), (99, 0, 300)], col


def test_layer_densities_above_the_surface_are_cut_too():
    layers = [{"top": 105, "bottom": 50, "layer_density": 200},
              {"top": 50, "bottom": 0, "layer_density": 300}]
    for method in (METHOD_INTERVAL_PRECEDENCE, METHOD_DEPTH_GRID_AVERAGING):
        r = analyze([], 100, layers, method=method)
        assert r["layer_fallback"] and abs(r["swe"] - 250.0) < 1e-9, (method, r["swe"])


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"{len(fns)} density tests passed")
