"""What each of the seven CSVs holds (cryopit/export.py). Plain asserts, no
test framework needed:  python3 tests/test_csv_export.py

Six files are the record of what was measured. Everything resolved from the
density profile as a whole is in density_gap_filled, once. Lists are joined
with "; ", heights are written as a person writes them, and a value not
recorded is -9999 (the SnowEx convention)."""
import csv
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from cryopit import __version__
from cryopit.export import export_from_payload

KINDS = ("siteDetails", "temperature", "density", "density_gap_filled",
         "LWC", "stratigraphy", "SSA")


def pit(**changes):
    """A pit with two profiles (A, B) and one Extra cut across their boundary
    at 50 cm, a soil temperature, and lists in weather, ground and SSA."""
    p = {
        "meta": {"pit_id": "CSV20260210", "campaign": "WY2026", "date": "2026-02-10",
                 "location": "Grand Mesa", "site": "Upper Ridge", "total_depth": 102,
                 "pit_open_time": "0915", "temp_time_start": "0930", "temp_time_end": "0948",
                 "density_resolution_method": "interval_precedence",
                 "density_cutter": "250 cc; 1000 cc"},
        "weather": {"sky": ["Few (<1/4)", "Overcast"]},
        "ground": {"condition": ["Frozen"], "vegetation": ["grass", "shrub"]},
        "temperature": [{"height": 100, "temp": -9.5}, {"height": 50, "temp": -5.2},
                        {"height": 0, "temp": -1.0}, {"height": -10, "temp": -0.3}],
        "density": [{"top": 100, "bottom": 90, "a": 180, "b": 185, "c": None},
                    {"top": 60, "bottom": 50, "a": 244, "b": 245, "c": None},
                    {"top": 55, "bottom": 45, "a": None, "b": None, "c": 262},
                    {"top": 50, "bottom": 40, "a": 260, "b": 260, "c": None}],
        "lwc": [], "stratigraphy": [], "ssa": [], "instruments": [],
        "ssa_calibration": {"instrument": "IceCube", "spectralon": [5, 25, 50, 99],
                            "calib_values": [0.11, 0.42]},
    }
    for key, value in changes.items():
        if key in p["meta"]:
            p["meta"][key] = value
        else:
            p[key] = value
    return p


def files(p):
    csvs = export_from_payload(p)
    assert len(csvs) == 7, sorted(csvs)
    return {kind: next(text for name, text in csvs.items()
                       if name.endswith(f"_{kind}_v01_0.csv")) for kind in KINDS}


def header(text):
    """The '# Key,Value' lines above the table, as a dict."""
    lines = list(csv.reader(io.StringIO(text)))
    return {row[0]: row[1:] for row in lines if row and row[0].startswith("# ")
            and len(row) == 2}


def table(text):
    """The table: its column names, then its rows."""
    lines = list(csv.reader(io.StringIO(text)))
    start = next(i for i, row in enumerate(lines) if len(row) > 2 or row[0] in (
        "# Height (cm)",))
    return lines[start], lines[start + 1:]


def test_derived_values_are_in_the_gap_filled_file_once():
    f = files(pit())
    gap = header(f["density_gap_filled"])
    assert gap["# Density Resolution Method"] == ["interval_precedence"]
    assert gap["# Derived By"] == [f"CryoPit {__version__}"]
    assert gap["# HS Used for Gap Filling (cm)"] == ["102"]
    assert "# Derived Bulk Density (kg/m3)" in gap and "# Derived SWE (mm)" in gap
    # One line per profile measured, each profile's own: A and B measured
    # 30 of the 102 cm, the Extra cut 10 cm.
    assert gap["# Measured Coverage A (%)"] == ["29.4"], gap
    assert gap["# Measured Coverage B (%)"] == ["29.4"], gap
    assert gap["# Measured Coverage Extra (%)"] == ["9.8"], gap
    for kind in KINDS:
        if kind == "density_gap_filled":
            continue
        for word in ("Derived", "Coverage", "Resolution Method", "Derivation"):
            assert word not in f[kind], (kind, word)
    assert not any("docs/DENSITY.md" in text for text in f.values())


def test_a_profile_never_measured_has_no_lines():
    only_ab = [r for r in pit()["density"] if r["c"] is None]
    gap = files(pit(density=only_ab))["density_gap_filled"]
    assert "Extra" not in gap
    nothing = files(pit(density=[]))["density_gap_filled"]
    assert "Coverage" not in nothing, nothing
    assert header(nothing)["# Derived Bulk Density (kg/m3)"] == ["-9999"]
    columns, rows = table(nothing)
    assert columns == ["# Top (cm)", "Bottom (cm)", "Density (kg/m3)", "Source"] and rows == []


def test_source_says_what_happened_and_measured_once():
    columns, rows = table(files(pit())["density_gap_filled"])
    assert columns == ["# Top (cm)", "Bottom (cm)", "Density Profile A (kg/m3)",
                       "Density Profile B (kg/m3)", "Extra Density (kg/m3)",
                       "Density (kg/m3)", "Source"], columns
    source = {(row[0], row[1]): row[-1] for row in rows}
    assert source[("102", "90")] == "A+B measured, extended to HS"
    assert source[("90", "60")] == "gap-filled (neighbor-mean)"
    assert source[("60", "50")] == "A+B measured"
    # Interval precedence gives 50-45 cm to the Extra cut, which starts higher
    assert source[("50", "45")] == "Extra measured, clipped"
    # clipped AND extended: the tag alone said only "clipped"
    assert source[("45", "0")] == "A+B measured, clipped, extended to 0"
    assert all(s.count("measured") <= 1 for s in source.values()), source
    # each profile column is that profile's own: A measured 260 over 50-40
    a = {(row[0], row[1]): row[2] for row in rows}
    assert a[("50", "45")] == "260.0", a


def test_profiles_are_named_in_one_order():
    rows = table(files(pit(density_resolution_method="depth_grid_averaging"))
                 ["density_gap_filled"])[1]
    overlap = [row[-1] for row in rows if "overlap" in row[-1]]
    assert overlap and set(overlap) == {"A+B+Extra measured, overlap-averaged"}, overlap


def test_heights_are_written_as_typed():
    gap = files(pit(total_depth=102.5))["density_gap_filled"]
    assert header(gap)["# HS Used for Gap Filling (cm)"] == ["102.5"]
    rows = table(gap)[1]
    assert rows[0][:2] == ["102.5", "90"] and rows[-1][1] == "0", rows


def test_temperature_times_are_header_lines():
    text = files(pit())["temperature"]
    h = header(text)
    assert h["# Temperature Start Time"] == ["09:30"]
    assert h["# Temperature End Time"] == ["09:48"]
    assert h["# Soil Temperature"] == ["Yes"]
    assert h["# Soil Temperature Depths (cm below snow-ground interface)"] == ["10"]
    columns, rows = table(text)
    assert columns == ["# Height (cm)", "Temperature (deg C)"]
    assert rows == [["100", "-9.5"], ["50", "-5.2"], ["0", "-1.0"], ["-10", "-0.3"]], rows
    untimed = header(files(pit(temp_time_start="", temp_time_end=""))["temperature"])
    assert untimed["# Temperature Start Time"] == untimed["# Temperature End Time"] == ["-9999"]


def test_stratigraphy_carries_each_layers_readings_and_their_mean():
    layers = [{"top": 102, "bottom": 60, "gtype": "RG", "hardness": "4F", "wetness": "D",
               "layer_density_a": 260, "layer_density_b": 265, "layer_density": 263,
               "comments": ""},
              {"top": 60, "bottom": 30, "gtype": "FC", "hardness": "1F", "wetness": "D",
               "layer_density_a": 300, "layer_density_b": None, "layer_density": 300,
               "comments": ""},
              {"top": 30, "bottom": 0, "gtype": "DH", "hardness": "4F", "wetness": "D",
               "layer_density_a": None, "layer_density_b": None, "layer_density": None,
               "comments": ""}]
    columns, rows = table(files(pit(stratigraphy=layers))["stratigraphy"])
    assert columns[8:] == ["Density A (kg/m3)", "Density B (kg/m3)",
                           "Avg Density (kg/m3)", "Comments"], columns
    assert [row[8:11] for row in rows] == [["260", "265", "263"],
                                           ["300", "-9999", "300"],
                                           ["-9999", "-9999", "-9999"]], rows


def test_lists_are_joined_with_semicolons():
    f = files(pit())
    site, ssa = header(f["siteDetails"]), header(f["SSA"])
    assert site["# Sky"] == ["Few (<1/4); Overcast"]
    assert site["# Vegetation"] == ["grass; shrub"]
    assert site["# Density Cutter"] == ["250 cc; 1000 cc"]
    assert ssa["# Spectralon Levels"] == ["5; 25; 50; 99"]
    assert ssa["# Calibration Values (V)"] == ["0.11; 0.42"]
    assert '"' not in f["siteDetails"] and '"' not in f["SSA"]


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"{len(fns)} CSV export tests passed")
