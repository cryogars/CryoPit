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
from cryopit.lwc import snowpro17_lwc, snowpro_lwc, wise_lwc
from cryopit.repository import LWC_INSTRUMENTS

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
               "layer_density_a": 260, "layer_density_b": 265, "layer_density": 262.5,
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
    assert [row[8:11] for row in rows] == [["260", "265", "262.5"],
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


# SnowEx's own published values, the oracle for the formula: pit 04T2 of
# SnowEx23 (NSIDC), 2023-04-18, its LWC file's Avg Density (kg/m3),
# Permittivity A and LWC-vol A (%), which that file gives to two decimals.
SNOWEX23_04T2 = [(173.0, 1.244, 0.03), (209.0, 1.357, 0.32), (251.0, 1.373, 0.05),
                 (246.0, 1.400, 0.23), (238.0, 1.452, 0.56), (232.0, 1.359, 0.14),
                 (263.0, 1.391, 0.04)]


def test_lwc_from_a_wise_is_snowex_s():
    for density, permittivity, published in SNOWEX23_04T2:
        got = round(wise_lwc(permittivity, density), 2)
        assert got == published, (density, permittivity, got, published)
    # Below zero is dry snow, written 0 as SnowEx writes it (SnowEx23 pit
    # DN471: 127.5 kg/m3 and permittivity 1.142 are published as 0.0).
    assert wise_lwc(1.142, 127.5) == 0.0
    assert wise_lwc(None, 200) is None and wise_lwc(1.3, None) is None


def test_lwc_from_a_snowpro_40_or_30_is_its_manual_s():
    # The manual's Eq. 2 is ε = 1 + 1.92 ρ + 0.44 ρ² + 0.206 W + 0.0046 W²,
    # ρ the dry density in g/cm3; the cutter weighs the water too.
    for dry, water in ((250, 3.0), (180, 0.5), (420, 8.0), (300, 15.0)):
        rho = dry / 1000
        eps = 1 + 1.92 * rho + 0.44 * rho ** 2 + 0.206 * water + 0.0046 * water ** 2
        got = snowpro_lwc(eps, dry + 10 * water)
        assert abs(got - water) < 0.01, (dry, water, got)
    dry_snow = 1 + 1.92 * 0.25 + 0.44 * 0.25 ** 2
    assert snowpro_lwc(dry_snow, 250) == 0.0
    assert snowpro_lwc(dry_snow - 0.1, 250) == 0.0          # below zero: dry
    assert snowpro_lwc(None, 250) is None and snowpro_lwc(1.3, None) is None


def test_lwc_from_a_snowpro_17_is_its_maker_s_fit():
    # Eq. 3, ρ = −59.938 x² + 586.514 x with x the permittivity less air's,
    # solved here by bisection; Eq. 4, W = 0.271 Δε³ − 2.688 Δε² + 10.337 Δε.
    def x_for(rho):
        lo, hi = 0.0, 3.0
        for _ in range(80):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if -59.938 * mid ** 2 + 586.514 * mid < rho else (lo, mid)
        return lo
    assert round(0.271 - 2.688 + 10.337, 2) == 7.92          # the manual's chart: about 8 at Δε 1
    for dry, rise in ((300, 1.0), (200, 0.3), (450, 2.5)):
        water = 0.271 * rise ** 3 - 2.688 * rise ** 2 + 10.337 * rise
        eps = 1 + x_for(dry) + rise
        got = snowpro17_lwc(eps, dry + 10 * water)
        assert abs(got - water) < 0.01, (dry, rise, got)
    assert snowpro17_lwc(1 + x_for(300), 300) < 0.005         # dry snow
    assert snowpro17_lwc(None, 300) is None


def test_a_serial_number_stays_text_in_a_spreadsheet():
    """Bare, Excel opens 0123 as 123 and 3-12 as a date, and saves it so."""
    def rows(sn):
        p = pit(instruments=[{"name": "Digital LWC", "used": "Y", "sn": sn}, {"name": "SMP", "used": "Y", "sn": ""}])
        p["meta"].update(lwc_instrument="SLF SnowPro-40", lwc_device_sn=sn)
        h = header(files(p)["siteDetails"])
        return h["# LWC Instrument SN"], h["# Instrument: Digital LWC"], h["# Instrument: SMP"]
    assert rows("0123") == (["SN 0123"], ["Y (SN 0123)"], ["Y"])
    assert rows("3-12") == (["SN 3-12"], ["Y (SN 3-12)"], ["Y"])
    assert rows("SN0123") == (["SN0123"], ["Y (SN0123)"], ["Y"])     # typed with it
    assert rows("") == (["-9999"], ["Y"], ["Y"])


def lwc_file(sensor):
    p = pit(lwc=[{"top": 100, "bottom": 90, "a": 1.452, "b": 1.05},   # density 182.5
                 {"top": 60, "bottom": 50, "a": 1.40, "b": None},      # density 244.5
                 {"top": 30, "bottom": 20, "a": 1.40, "b": 1.41}])     # no density at 30
    p["meta"]["lwc_instrument"] = sensor
    return files(p)["LWC"]


def test_lwc_file_has_snowex_s_columns_and_lwc_for_a_wise():
    text = lwc_file("A2 Photonic WISe")
    columns, rows = table(text)
    assert columns == ["# Top (cm)", "Bottom (cm)", "Avg Density (kg/m3)", "Permittivity A",
                       "Permittivity B", "LWC-vol A (%)", "LWC-vol B (%)"], columns
    assert header(text)["# LWC-vol Formula"] == ["A2 Photonic WISe (SnowEx)"]

    def one(permittivity, density):
        return str(round(wise_lwc(permittivity, density), 1))

    assert rows[0][2:] == ["182.5", "1.452", "1.05", one(1.452, 182.5), "0.0"], rows[0]
    assert rows[0][5] != "0.0"                    # 1.452 at 182.5 kg/m3 is wet
    # No reading, or no density at that height: nothing to work it out from.
    assert rows[1][2:] == ["244.5", "1.4", "-9999", one(1.40, 244.5), "-9999"], rows[1]
    assert rows[2][2:] == ["-9999", "1.4", "1.41", "-9999", "-9999"], rows[2]


def test_each_sensor_s_readings_become_lwc_with_its_own_formula():
    formulas = {"SLF SnowPro-40": ("SLF SnowPro manual 3.01, Eq. 2 (Denoth 1989)", snowpro_lwc),
                "SLF SnowPro-30": ("SLF SnowPro manual 3.01, Eq. 2 (Denoth 1989)", snowpro_lwc),
                "SLF SnowPro-17": ("SLF SnowPro manual 3.01, Eq. 3 and 4 (SnowPro-17)", snowpro17_lwc),
                "A2 Photonic WISe": ("A2 Photonic WISe (SnowEx)", wise_lwc)}
    assert set(formulas) == set(LWC_INSTRUMENTS)
    first = {}
    for sensor, (label, formula) in formulas.items():
        text = lwc_file(sensor)
        assert header(text)["# LWC-vol Formula"] == [label], sensor
        row = table(text)[1][0]
        assert row[5:] == [str(round(formula(1.452, 182.5), 1)), str(round(formula(1.05, 182.5), 1))], (sensor, row)
        first[sensor] = row[5]
    # 1.452 at 182.5 kg/m3, sensor by sensor: the formulas disagree
    assert first["SLF SnowPro-40"] == first["SLF SnowPro-30"]
    assert len({first["SLF SnowPro-40"], first["SLF SnowPro-17"], first["A2 Photonic WISe"]}) == 3, first


def test_lwc_is_not_worked_out_without_a_sensor():
    text = lwc_file("")
    assert header(text)["# LWC-vol Formula"] == ["-9999"]
    columns, rows = table(text)
    assert all(row[5:] == ["-9999", "-9999"] for row in rows), rows
    assert rows[0][3:5] == ["1.452", "1.05"]   # the readings are still there


def test_lwc_beyond_the_sensor_s_range_is_9999():
    # The SnowPro manual's "Snow moisture range 0..20 vol. %": past it the
    # -17's formula runs off (425 % at 12, 550 kg/m3), and no sensor measures it.
    for sensor in LWC_INSTRUMENTS:
        p = pit(lwc=[{"top": 100, "bottom": 90, "a": 12, "b": 1.6}])
        p["meta"]["lwc_instrument"] = sensor
        text = files(p)["LWC"]
        assert header(text)["# LWC-vol Range"] == ["0-20 %, -9999 above it"], sensor
        row = table(text)[1][0]
        assert row[3:5] == ["12", "1.6"], row            # the readings are kept
        assert row[5] == "-9999" and 0 <= float(row[6]) <= 20, (sensor, row)
    assert snowpro17_lwc(12, 182.5) > 100                # what the range keeps out
    assert header(lwc_file(""))["# LWC-vol Range"] == ["-9999"]


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"{len(fns)} CSV export tests passed")
