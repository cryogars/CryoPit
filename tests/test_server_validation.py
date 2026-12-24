"""The server enforces the form's blocking rules itself.

The browser's validate() stops bad input before Archive, but it only protects
requests that come from the form. These tests post straight to /api/archive,
the way any other client could, and check that every rule the form blocks on
is also refused by the server with a 400 and a clear message, never a 500,
and that nothing reaches the database or the export folder.

Before this was enforced, numbers sent as text skipped every range check:
{"a": "5000"} archived a 5000 kg/m3 density (denser than ice), and a text
total depth switched off the "top above total depth" rule.

/api/download is held to the same rules (the form blocks Download on them
too). /api/profile checks types only, because the preview renders unfinished
pits and writes nothing. Malformed input to any of the three is a 400, never
a 500.

Run:  python3 tests/test_server_validation.py
"""
from __future__ import annotations

import copy
import html as html_lib
import json
import os
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="cryopit-server-validation-"))
DB_FILE = str(TMP / "cryopit.db")
EXPORTS_DIR = str(TMP / "exports")
os.environ.update({
    "CRYOPIT_DATA_DIR": str(TMP),
    "CRYOPIT_ENABLE_EDIT": "true",
    "CRYOPIT_TRUST_PROXY_AUTH": "false",
    "CRYOPIT_RATE_LIMIT_WRITES_PER_MINUTE": "10000",
    "CRYOPIT_RATE_LIMIT_EXPORTS_PER_MINUTE": "10000",
    "CRYOPIT_RATE_LIMIT_PREVIEWS_PER_MINUTE": "10000",
})

from cryopit import make_app  # noqa: E402
import cryopit.web as web  # noqa: E402

# Validation is the subject here; plotting has its own suite.
web._render_figures = lambda payload: (b"png", b"pdf")
app = make_app()
client = app.test_client()
TOKEN = re.search(r"const CSRF_TOKEN = '([^']+)'",
                  client.get("/").get_data(as_text=True)).group(1)
HEADERS = {"X-CryoPit-CSRF": TOKEN}

VALID = {
    "meta": {"pit_id": "VALID20260210", "location": "Test location", "site": "Test site",
             "campaign": "WY2026", "date": "2026-02-10", "total_depth": 100,
             "recorded_by": "Tester", "surveyors": "Tester", "pit_open_time": "0830",
             "temp_time_start": "0835", "temp_time_end": "0850",
             "density_resolution_method": "interval_precedence"},
    "weather": {}, "ground": {"swe_samples": [{"sample": "A", "depth": 40, "swe": 120, "density": None}]},
    "temperature": [{"height": 100, "temp": -6.5}, {"height": 0, "temp": -0.5}],
    "density": [{"top": 100, "bottom": 50, "a": 300, "b": 310, "c": None}],
    "lwc": [{"top": 50, "bottom": 45, "a": 1.8, "b": None}],
    "stratigraphy": [{"top": 100, "bottom": 0, "gtype": "RG", "hardness": "1F", "wetness": "D",
                      "layer_density_a": 300, "layer_density_b": None, "layer_density": 300,
                      "comments": ""}],
    "ssa": [], "instruments": [],
    "ssa_calibration": {"instrument": "", "operator": "", "measured_at": "",
                        "spectralon": [], "calib_values": [], "notes": ""},
    "attachment_manifest": [],
}

_counter = 0


def pit(edit):
    """A copy of VALID with a unique Pit ID, changed by ``edit``."""
    global _counter
    _counter += 1
    p = copy.deepcopy(VALID)
    p["meta"]["pit_id"] = f"CASE{_counter:03d}"
    edit(p)
    return p


def archived(pit_id):
    """True when anything for this Pit ID reached the database or export folder."""
    conn = sqlite3.connect(DB_FILE)
    try:
        in_db = conn.execute("SELECT COUNT(*) FROM sites WHERE pit_id=?",
                             (str(pit_id),)).fetchone()[0] > 0
    finally:
        conn.close()
    exports = TMP / "exports"
    on_disk = exports.exists() and any(str(pit_id) in d.name for d in exports.iterdir())
    return in_db or on_disk


def assert_refused(edit, expected_text):
    p = pit(edit)
    pid = p["meta"].get("pit_id")
    r = client.post("/api/archive", json=p, headers=HEADERS)
    body = r.get_json(silent=True) or {}
    assert r.status_code == 400, f"expected 400, got {r.status_code}: {body}"
    assert body.get("ok") is False
    assert expected_text in (body.get("msg") or ""), f"{expected_text!r} not in {body.get('msg')!r}"
    if isinstance(pid, str) and pid.strip():
        assert not archived(pid), f"{pid} was archived despite being refused"


def test_valid_pit_still_archives():
    p = pit(lambda p: None)
    r = client.post("/api/archive", json=p, headers=HEADERS)
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["ok"] is True
    assert archived(p["meta"]["pit_id"])


# -- the bypasses that were demonstrated ------------------------------------

def test_density_sent_as_text_is_refused():
    def edit(p):
        p["density"][0]["a"] = "5000"
    assert_refused(edit, "Density interval 1: a must be a number")


def test_total_depth_sent_as_text_is_refused():
    def edit(p):
        p["meta"]["total_depth"] = "100"
        p["density"][0]["top"] = 400
    assert_refused(edit, "Total depth must be a number")


def test_text_top_next_to_numeric_bottom_is_a_400_not_a_500():
    def edit(p):
        p["density"][0]["top"] = "50"
    assert_refused(edit, "Density interval 1: top must be a number")


def test_non_object_row_is_a_400_not_a_500():
    def edit(p):
        p["density"] = ["oops"]
    assert_refused(edit, "Density interval 1 must be an object")


def test_numeric_date_is_a_400_not_a_500():
    def edit(p):
        p["meta"]["date"] = 20260210
    assert_refused(edit, "Date must be text")


def test_true_false_and_non_finite_numbers_are_refused():
    assert_refused(lambda p: p["temperature"][0].__setitem__("temp", True),
                   "Temperature row 1: temp must be a number")
    assert_refused(lambda p: p["density"][0].__setitem__("b", float("nan")),
                   "Density interval 1: b must be a number")
    assert_refused(lambda p: p["meta"].__setitem__("elevation", float("inf")),
                   "Elevation must be a number")


def test_every_numeric_section_is_type_checked():
    cases = [
        (lambda p: p["lwc"][0].__setitem__("a", "1.8"), "LWC interval 1: a must be a number"),
        (lambda p: p["stratigraphy"][0].__setitem__("layer_density_a", "300"),
         "Layer 1: layer_density_a must be a number"),
        (lambda p: p["temperature"][1].__setitem__("height", "0"),
         "Temperature row 2: height must be a number"),
        (lambda p: p["ssa"].append({"height": "30", "signal": 0.5}), "SSA row 1: height must be a number"),
        (lambda p: p["ground"]["swe_samples"][0].__setitem__("swe", "120"),
         "SWE sample 1: swe must be a number"),
        (lambda p: p["ssa_calibration"].__setitem__("spectralon", ["0.99"]),
         "SSA calibration spectralon must be a list of numbers"),
        (lambda p: p["stratigraphy"][0].__setitem__("gtype", 5), "Layer 1: gtype must be text"),
    ]
    for edit, text in cases:
        assert_refused(edit, text)


# -- rules the form blocks on that the server did not enforce ---------------

def test_every_required_identity_field_is_enforced():
    for key, label in (("location", "Location"), ("site", "Site"),
                       ("recorded_by", "Recorded by"), ("surveyors", "Field observers"),
                       ("date", "Date")):
        assert_refused(lambda p, k=key: p["meta"].__setitem__(k, ""), label)
        assert_refused(lambda p, k=key: p["meta"].__setitem__(k, "   "), label)


def test_missing_fields_are_listed_together():
    def edit(p):
        p["meta"]["location"] = ""
        p["meta"]["recorded_by"] = ""
    assert_refused(edit, "Missing required field(s): Location, Recorded by.")


def test_date_must_be_a_real_iso_date():
    for bad in ("2026-02-30", "20260210", "02/10/2026", "2026-2-10"):
        assert_refused(lambda p, b=bad: p["meta"].__setitem__("date", b),
                       "must be a real date in YYYY-MM-DD form")


def test_a_date_after_today_is_the_forms_question_not_a_refusal():
    # the server's own clock may be the wrong one
    assert_archives(lambda p: p["meta"].update(date="3036-12-16", pit_id="AHEAD30361216"))


def test_times_must_be_valid_hhmm():
    for key, label in (("pit_open_time", "Pit open"), ("temp_time_start", "Profile start"),
                       ("temp_time_end", "Profile end")):
        for bad in ("2460", "0875", "830", "08:30"):
            assert_refused(lambda p, k=key, b=bad: p["meta"].__setitem__(k, b), label)

    def calibration(p):
        p["ssa_calibration"]["instrument"] = "IceCube"
        p["ssa_calibration"]["measured_at"] = "9999"
    assert_refused(calibration, "Calibration time")


def test_layer_density_a_and_b_are_range_checked():
    assert_refused(lambda p: p["stratigraphy"][0].__setitem__("layer_density_a", 950),
                   "Layer density 950 kg/m³ in ρA at 100–0 cm is outside 1–917 kg/m³ (ice is 917).")
    assert_refused(lambda p: p["stratigraphy"][0].__setitem__("layer_density_b", 0),
                   "Layer density 0 kg/m³ in ρB at 100–0 cm is outside 1–917 kg/m³ (ice is 917).")
    # the layer's density is the mean of its readings, so it never comes alone
    assert_refused(lambda p: p["stratigraphy"][0].update(layer_density_a=None, layer_density_b=None,
                                                         layer_density=300),
                   "Layer 1: layer_density needs layer_density_a or layer_density_b.")


# -- rules that already held still hold -------------------------------------

def test_existing_range_rules_still_hold():
    """Named by interval and reading, as the form's Archive refusal names them."""
    assert_refused(lambda p: p["density"][0].__setitem__("a", 5000),
                   "Density 5000 kg/m³ in profile A at 100–50 cm is outside 1–917 kg/m³ (ice is 917).")
    assert_refused(lambda p: p["density"][0].__setitem__("top", 400),
                   "Density interval 400–50 cm starts more than 10 cm above the 100 cm snow surface.")
    assert_refused(lambda p: p["density"][0].update(top=40, bottom=50),
                   "Density interval 40–50 cm needs a top greater than the bottom.")
    assert_refused(lambda p: p["density"][0].update(top=10, bottom=-5),
                   "Density interval 10–-5 cm goes below the ground (0 cm).")
    assert_refused(lambda p: p["lwc"][0].__setitem__("a", 20),
                   "Permittivity 20 in profile A at 50–45 cm is outside snow's range: "
                   "above 1 (air), up to 12 (slush).")
    assert_refused(lambda p: p["stratigraphy"][0].update(top=40, bottom=60),
                   "Stratigraphy layer 40–60 cm needs a top greater than the bottom.")


def test_interval_rules_group_their_rows():
    """One message per rule, naming every interval that breaks it."""
    def density(*rows):
        return lambda p: p.__setitem__("density", [dict(zip(("top", "bottom", "a", "b", "c"), r)) for r in rows])
    assert_refused(density((100, 90, 250, None, None), (50, 60, 250, None, None), (30, 40, 260, None, None)),
                   "Density intervals 50–60, 30–40 cm need a top greater than the bottom.")
    assert_refused(density((100, 50, 1000, 950, None), (50, 0, 250, None, None)),
                   "Densities 1000 kg/m³ in profile A at 100–50 cm and 950 kg/m³ in profile B at "
                   "100–50 cm are outside 1–917 kg/m³ (ice is 917).")
    assert_refused(density(*[(h + 5, h, 2000, None, None) for h in range(70, -10, -10)]),
                   "Densities 2000 kg/m³ in profile A at 75–70 cm, 2000 kg/m³ in profile A at 65–60 cm, "
                   "2000 kg/m³ in profile A at 55–50 cm, 2000 kg/m³ in profile A at 45–40 cm, "
                   "2000 kg/m³ in profile A at 35–30 cm, 2000 kg/m³ in profile A at 25–20 cm and 2 more")


def assert_archives(edit):
    p = pit(edit)
    r = client.post("/api/archive", json=p, headers=HEADERS)
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["ok"] is True
    assert archived(p["meta"]["pit_id"])


def test_up_to_10_cm_above_the_surface_archives_in_every_table():
    """An uneven pit-wall surface: the form warns and the server accepts, in
    every table. Beyond 10 cm it is a typo."""
    assert_archives(lambda p: p["density"][0].__setitem__("top", 110))
    assert_archives(lambda p: p["lwc"][0].update(top=108))
    assert_archives(lambda p: p["stratigraphy"][0].__setitem__("top", 105))
    assert_archives(lambda p: p.update(
        ssa=[{"height": 110, "signal": 1.1, "reflectance": 20.5, "ssa": 25}], instruments=[SSA_ROW_USED]))
    assert_refused(lambda p: p["density"][0].__setitem__("top", 110.5),
                   "Density interval 110.5–50 cm starts more than 10 cm above the 100 cm snow surface.")
    assert_refused(lambda p: p["lwc"][0].update(top=120),
                   "LWC interval 120–45 cm starts more than 10 cm above the 100 cm snow surface.")
    assert_refused(lambda p: p["stratigraphy"][0].__setitem__("top", 111),
                   "Stratigraphy layer 111–0 cm starts more than 10 cm above the 100 cm snow surface.")


def test_ssa_heights_are_checked():
    """SSA measures snow: the §5–§7 band above the surface, nothing below the
    ground. Named by height, in the form's words."""
    def ssa(*heights):
        return lambda p: p.update(instruments=[SSA_ROW_USED], ssa=[
            {"height": h, "signal": 1.1, "reflectance": 20.5, "ssa": 25} for h in heights])
    assert_refused(ssa(150, 120, 50),
                   "SSA heights 150, 120 cm are more than 10 cm above the 100 cm snow surface.")
    assert_refused(ssa(50, -5), "SSA height -5 cm is below the ground (0 cm).")
    assert_archives(ssa(105, 50, 0))


def test_temperatures_outside_plausible_snow_are_refused_by_height_and_value():
    """Below -40 or above +10 °C is not snow; the message names the row by its
    height and reading, in the words the form's Archive refusal uses."""
    def temps(*rows):
        return lambda p: p.__setitem__("temperature", [{"height": h, "temp": t} for h, t in rows])
    assert_refused(temps((100, 1000), (0, -1)),
                   "+1000 °C at 100 cm is above any plausible snow temperature.")
    assert_refused(temps((100, 10.1), (0, -1)),
                   "+10.1 °C at 100 cm is above any plausible snow temperature.")
    assert_refused(temps((100, -45), (0, -1)),
                   "-45 °C at 100 cm is below any plausible snow temperature.")
    assert_refused(temps((100, 20), (50, 15), (0, -1)),
                   "+20 °C at 100 cm and +15 °C at 50 cm are above any plausible snow temperature.")
    assert_refused(temps((100, -5), (None, 28)),
                   "+28 °C with no height is above any plausible snow temperature.")
    assert_refused(temps(*[(h, 20) for h in (90, 80, 70, 60, 50, 40, 30, 20)]),
                   "+20 °C at 90 cm, +20 °C at 80 cm, +20 °C at 70 cm, +20 °C at 60 cm, "
                   "+20 °C at 50 cm, +20 °C at 40 cm and 2 more are above")
    assert_refused(temps((150, -5), (120, -4), (0, -1)),
                   "Temperature heights 150, 120 cm are more than 10 cm above the 100 cm snow surface.")
    assert_refused(temps((100, -5), (-11, -1)),
                   "Temperature height -11 cm is more than 10 cm below the ground.")


def test_temperature_limits_and_soil_readings_are_accepted():
    """-40 and +10 °C themselves only warn in the form, and a soil reading down
    to -10 cm is a real measurement: all archive."""
    for rows in ([(100, -40), (0, -1)], [(100, 10), (0, 0.5)], [(100, -5), (0, -1), (-10, 1.5)],
                 [(110, -5), (0, -1)]):
        p = pit(lambda p: p.__setitem__("temperature", [{"height": h, "temp": t} for h, t in rows]))
        r = client.post("/api/archive", json=p, headers=HEADERS)
        assert r.status_code == 200, (rows, r.get_json())


def test_blank_optional_values_are_still_accepted():
    """null and '' stay valid for every optional field: partial rows archive."""
    def edit(p):
        p["meta"].update(pit_open_time="", temp_time_start=None, elevation=None)
        p["density"].append({"top": 50, "bottom": 0, "a": None, "b": None, "c": None})
        p["temperature"].append({"height": 50, "temp": None})
    p = pit(edit)
    r = client.post("/api/archive", json=p, headers=HEADERS)
    assert r.status_code == 200, r.get_json()


def test_density_method_of_wrong_type_is_a_400_not_a_500():
    for bad in (["interval_precedence"], {"x": 1}, 5):
        assert_refused(lambda p, b=bad: p["meta"].__setitem__("density_resolution_method", b),
                       "Density resolution method must be text.")


def test_a_pit_without_a_density_method_is_refused():
    for edit in (lambda p: p["meta"].pop("density_resolution_method"),
                 lambda p: p["meta"].__setitem__("density_resolution_method", "")):
        assert_refused(edit, "Density resolution method must be interval_precedence "
                             "or depth_grid_averaging.")


# -- Download and Profile preview -------------------------------------------

def test_download_enforces_the_archive_rules():
    """The form blocks Download on the same rules as Archive; so does the server."""
    for edit, text in (
        (lambda p: p["meta"].__setitem__("location", ""), "Location"),
        (lambda p: p["density"][0].__setitem__("a", "5000"), "Density interval 1: a must be a number"),
        (lambda p: p["density"][0].__setitem__("a", 5000), "outside 1–917 kg/m³"),
        (lambda p: p["meta"].__setitem__("date", 20260210), "Date must be text"),
    ):
        r = client.post("/api/download", json=pit(edit), headers=HEADERS)
        body = r.get_json(silent=True) or {}
        assert r.status_code == 400, f"download: expected 400, got {r.status_code}"
        assert text in (body.get("msg") or ""), f"{text!r} not in {body.get('msg')!r}"
    r = client.post("/api/download", json=pit(lambda p: None), headers=HEADERS)
    assert r.status_code == 200 and r.mimetype == "application/zip", r.status_code


def test_download_leaves_out_rows_with_nothing_recorded():
    """Download applies Archive's rule: a height with no reading is not in the
    files. Validation runs first, on the rows as sent."""
    import io
    import zipfile

    def edit(p):
        p["temperature"].append({"height": 37, "temp": None})
    r = client.post("/api/download", json=pit(edit), headers=HEADERS)
    assert r.status_code == 200, r.status_code
    with zipfile.ZipFile(io.BytesIO(r.data)) as z:
        name = next(n for n in z.namelist() if "emperature" in n and n.endswith(".csv"))
        text = z.read(name).decode("utf-8")
    assert "\n37," not in text, text


def test_profile_rejects_bad_types_but_still_previews_unfinished_pits():
    """The preview writes nothing and renders work in progress, so it checks
    types only; it must not start requiring identity fields."""
    r = client.post("/api/profile", json=pit(lambda p: p["temperature"][0].__setitem__("temp", "5")),
                    headers=HEADERS)
    assert r.status_code == 400, r.status_code
    assert "Temperature row 1: temp must be a number" in r.get_json()["msg"]

    unfinished = {"meta": {"total_depth": 100, "density_resolution_method": "interval_precedence"},
                  "density": [{"top": 100, "bottom": 50, "a": 300}],
                  "temperature": [], "stratigraphy": []}
    r = client.post("/api/profile", json=unfinished, headers=HEADERS)
    assert r.status_code == 200 and r.mimetype == "image/png", r.status_code

    # The form's method dropdown always holds one, and the preview names a
    # missing one in the words Archive uses.
    del unfinished["meta"]["density_resolution_method"]
    r = client.post("/api/profile", json=unfinished, headers=HEADERS)
    assert r.status_code == 400 and r.get_json()["msg"] == (
        "Density resolution method must be interval_precedence or depth_grid_averaging."), r.get_json()


def test_no_endpoint_crashes_on_malformed_input():
    """Wrong containers and values in every section: 400, never 500."""
    shapes = []
    for key in ("meta", "weather", "ground", "temperature", "density", "lwc", "stratigraphy",
                "ssa", "instruments", "ssa_calibration"):
        for bad in ("abc", 5, True, [1], {"x": 1}, float("nan")):
            shapes.append(lambda p, k=key, b=bad: p.__setitem__(k, b))
    for section in ("temperature", "density", "lwc", "stratigraphy", "ssa", "instruments"):
        for bad in ("abc", None, [], 0):
            shapes.append(lambda p, s=section, b=bad: p[s].__setitem__(0, b) if p[s] else p[s].append(b))
    for edit in shapes:
        for endpoint in ("/api/archive", "/api/download", "/api/profile"):
            r = client.post(endpoint, json=pit(edit), headers=HEADERS)
            assert r.status_code < 500, f"{endpoint} crashed with {r.status_code}"


# -- site-measurement limits --------------------------------------------------

def test_site_measurement_limits_block_impossible_values():
    for edit, text in (
        (lambda p: p["meta"].__setitem__("total_depth", 1201),
         "Total depth (1201 cm) exceeds 1200 cm, deeper than any recorded seasonal snowpack."),
        (lambda p: p["meta"].__setitem__("total_depth", -5), "Total depth (-5 cm) cannot be negative."),
        (lambda p: p["meta"].__setitem__("slope_angle", 91), "Slope (91°) must be between 0 and 90°."),
        (lambda p: p["meta"].__setitem__("slope_angle", -1), "Slope (-1°) must be between 0 and 90°."),
        (lambda p: p["meta"].__setitem__("latitude", 90.5), "Latitude (90.5°) must be between -90 and 90°."),
        (lambda p: p["meta"].__setitem__("longitude", -181), "Longitude (-181°) must be between -180 and 180°."),
        (lambda p: p["meta"].__setitem__("elevation", 9000), "Elevation (9000 m) must be between -430 and 8850 m."),
        (lambda p: p["meta"].__setitem__("elevation", -500), "Elevation (-500 m) must be between -430 and 8850 m."),
    ):
        assert_refused(edit, text)


def test_site_measurement_limits_accept_their_boundaries():
    """The limits are inclusive, and 501-1200 cm only warns in the form."""
    def edit(p):
        p["meta"].update(total_depth=1200, slope_angle=90, latitude=-90, longitude=180,
                         elevation=8850)
    p = pit(edit)
    r = client.post("/api/archive", json=p, headers=HEADERS)
    assert r.status_code == 200, r.get_json()
    p = pit(lambda p: p["meta"].update(total_depth=650, elevation=-430, slope_angle=0))
    r = client.post("/api/archive", json=p, headers=HEADERS)
    assert r.status_code == 200, r.get_json()


def test_interval_board_samples_are_snow():
    """§3: depth above 0 and up to 1200 cm, SWE above 0, density 1–917 kg/m³ as in §5."""
    def samples(*rows):
        return lambda p: p["ground"].__setitem__("swe_samples", [dict(zip(("sample", "depth", "swe", "density"), r)) for r in rows])
    for edit, text in (
        (samples(("A", 20, 60, 300), ("B", 20, None, 5000)),
         "Interval board sample B: density (5000 kg/m³) is outside 1–917 kg/m³ (ice is 917)."),
        (samples(("A", 20, None, 0)), "Interval board sample A: density (0 kg/m³) is outside 1–917 kg/m³ (ice is 917)."),
        (samples(("C", 0, None, 300)), "Interval board sample C: depth (0 cm) must be above 0."),
        (samples(("A", -4, None, None)), "Interval board sample A: depth (-4 cm) must be above 0."),
        (samples(("B", 1200.5, None, 300)), "Interval board sample B: depth (1200.5 cm) exceeds 1200 cm, "
                                            "deeper than any recorded seasonal snowpack."),
        (samples(("A", 10, -3, None)), "Interval board sample A: SWE (-3 mm) must be above 0."),
    ):
        assert_refused(edit, text)
    r = client.post("/api/archive", json=pit(samples(("A", 10, None, 917), ("B", 0.5, 0.1, None),
                                                    ("C", 1200, None, 300))), headers=HEADERS)
    assert r.status_code == 200, r.get_json()


def test_download_also_blocks_an_impossible_depth():
    r = client.post("/api/download", json=pit(lambda p: p["meta"].__setitem__("total_depth", 5000)),
                    headers=HEADERS)
    assert r.status_code == 400 and "exceeds 1200 cm" in r.get_json()["msg"]


# -- dropdown values ----------------------------------------------------------

def test_dropdown_values_must_be_one_of_the_forms_choices():
    for edit, text in (
        (lambda p: p["stratigraphy"][0].__setitem__("gtype", "XYZ"), "Layer 1: grain type 'XYZ'"),
        (lambda p: p["stratigraphy"][0].__setitem__("hardness", "Q"), "Layer 1: hand hardness 'Q'"),
        (lambda p: p["stratigraphy"][0].__setitem__("wetness", "wet"), "Layer 1: wetness 'wet'"),
        (lambda p: p["ssa"].append({"height": 30, "ssa": 20, "grain_type": "XYZ"}), "SSA row 1: grain type 'XYZ'"),
    ):
        assert_refused(edit, text)


# -- values no field of the form can hold --------------------------------------
# The stress run sent each of these; the first three failed with a 500 or with
# "The pit could not be saved", the rest were saved as sent.

SSA_ROW_USED = {"name": "SSA / NIR Box", "sn": "", "used": "Y"}


def test_values_no_field_can_hold_are_refused():
    for edit, text in (
        (lambda p: p["meta"].__setitem__("utm_easting", 2 ** 64),
         "Utm easting (18446744073709551616) is out of range."),
        (lambda p: p["meta"].__setitem__("utm_northing", 1.8e19), "Utm northing"),
        (lambda p: p["ground"]["swe_samples"][0].__setitem__("depth", -2e9),
         "Ground swe samples 1 depth (-2000000000) is out of range."),
        (lambda p: p.__setitem__("site_id", 123), "site_id must be text."),
        (lambda p: p["meta"].__setitem__("location", "Ridge \ud800"),
         "Location contains text that is not valid Unicode."),
        (lambda p: p.__setitem__("note_from_another_client", "\udfff"),
         "Note from another client contains text that is not valid Unicode."),
        (lambda p: p["meta"].__setitem__("\ud800", 1), "A field name contains characters"),
        (lambda p: p["meta"].__setitem__("comments", "crust\x00"),
         "Comments contains a control character."),
        (lambda p: p["stratigraphy"][0].__setitem__("comments", "\x1b[31mred"),
         "Layer 1: comments contains a control character."),
        (lambda p: p["meta"].__setitem__("location", "Ridge\nNorth"), "Location must be one line."),
        (lambda p: p["meta"].__setitem__("figure_title", "Two\rlines"), "Figure title must be one line."),
    ):
        assert_refused(edit, text)


def test_tabs_and_comment_line_breaks_are_kept():
    def edit(p):
        p["meta"]["location"] = "Ridge\tNorth"
        p["meta"]["comments"] = "line one\nline two\r\nline three"
        p["meta"]["comment_misc"] = "a\nb"
        p["meta"]["utm_northing"] = 9999999.5   # a real northing passes the limit
    p = pit(edit)
    r = client.post("/api/archive", json=p, headers=HEADERS)
    assert r.status_code == 200, r.get_json()
    loaded = client.get(f"/api/load/{r.get_json()['site_id']}").get_json()["pit"]["meta"]
    assert loaded["location"] == "Ridge\tNorth"
    assert loaded["comments"] == "line one\nline two\r\nline three"


def test_download_and_preview_refuse_them_too():
    # A lone surrogate made the download a 500 (UnicodeEncodeError writing the ZIP).
    r = client.post("/api/download", json=pit(lambda p: p["meta"].__setitem__("site", "\ud83d")),
                    headers=HEADERS)
    assert r.status_code == 400 and "not valid Unicode" in r.get_json()["msg"]
    r = client.post("/api/profile", json=pit(lambda p: p["temperature"][0].__setitem__("temp", 1e300)),
                    headers=HEADERS)
    assert r.status_code == 400 and "Temperature row 1: temp" in r.get_json()["msg"]


def test_text_longer_than_its_field_is_refused():
    # A 30,000-character location took 11 s to draw while every other archive
    # waited; a Pit ID of a few hundred characters left its pit pending
    # ("File name too long").
    for edit, text in (
        (lambda p: p["meta"].__setitem__("pit_id", "P" * 25), "Pit ID is longer than 24 characters."),
        (lambda p: p["meta"].__setitem__("campaign", "C" * 25), "Campaign is longer than 24 characters."),
        (lambda p: p["meta"].__setitem__("location", "L" * 201), "Location is longer than 200 characters."),
        (lambda p: p["meta"].__setitem__("figure_title", "T" * 30000),
         "Figure title is longer than 200 characters."),
        (lambda p: p["stratigraphy"][0].__setitem__("comments", "c" * 201),
         "Layer 1: comments is longer than 200 characters."),
        (lambda p: p.__setitem__("instruments", [{"name": "N" * 201, "sn": "", "used": "N"}]),
         "Instrument row 1: name is longer than 200 characters."),
        (lambda p: p["meta"].__setitem__("comments", "x" * 5001), "Comments is longer than 5,000 characters."),
    ):
        assert_refused(edit, text)


def test_text_at_its_limit_archives_and_names_its_files():
    def edit(p):
        p["meta"]["pit_id"] = "P" * 20 + f"{_counter:04d}"
        p["meta"]["campaign"] = "C" * 24
        p["meta"]["location"] = "L" * 200
        p["meta"]["figure_title"] = "T" * 200
        p["meta"]["comments"] = "x" * 5000
    r = client.post("/api/archive", json=pit(edit), headers=HEADERS)
    assert r.status_code == 200, r.get_json()
    files = [f for f in Path(r.get_json()["folder"]).rglob("*") if f.is_file()]
    assert files and max(len(f.name.encode()) for f in files) < 255


def test_the_preview_refuses_long_text_before_drawing_it():
    import time
    start = time.monotonic()
    r = client.post("/api/profile", json=pit(lambda p: p["meta"].__setitem__("location", "L" * 30000)),
                    headers=HEADERS)
    assert r.status_code == 400 and "Location is longer than 200 characters." in r.get_json()["msg"]
    assert time.monotonic() - start < 2


def test_the_page_gets_the_servers_text_limits():
    from cryopit.text_limits import TEXT_LIMITS
    page = client.get("/").get_data(as_text=True)
    assert f"const TEXT_LIMITS = {json.dumps(TEXT_LIMITS, sort_keys=True)};" in page


def test_fixed_choice_fields_hold_only_the_forms_choices():
    for edit, text in (
        (lambda p: p["ground"].__setitem__("roughness", "Bumpy"), "Ground roughness 'Bumpy'"),
        (lambda p: p["ground"].__setitem__("canopy", "Dense"), "Ground canopy 'Dense'"),
        (lambda p: p["ground"].__setitem__("snow_cover", "Full"), "Ground snow cover 'Full'"),
        (lambda p: p["ground"].__setitem__("standing_water", "Y"), "Ground standing water 'Y'"),
        (lambda p: p["ground"].__setitem__("melt_evidence", "Yes"), "Ground melt evidence 'Yes'"),
        (lambda p: p["ground"].__setitem__("vegetation", ["grass", "cactus"]), "Vegetation has an invalid value."),
        (lambda p: p["meta"].__setitem__("utm_hemisphere", "n"), "Utm hemisphere 'n'"),
        (lambda p: p["meta"].__setitem__("coord_source", "gps"), "Coord source 'gps'"),
        (lambda p: p["meta"].__setitem__("gps_uncertainty_unit", "km"), "Gps uncertainty unit 'km'"),
        (lambda p: p["ssa_calibration"].__setitem__("instrument", "IceCube 2"), "SSA instrument 'IceCube 2'"),
        (lambda p: p["ground"]["swe_samples"][0].__setitem__("sample", "D"),
         "SWE sample 1: sample must be A, B or C."),
        (lambda p: p["ground"]["swe_samples"].append({"sample": "A", "depth": 41, "swe": 118}),
         "SWE sample A is given twice."),
    ):
        assert_refused(edit, text)


def test_every_fixed_choice_the_form_offers_is_accepted():
    from cryopit.repository import (_GROUND_CHOICES, _META_CHOICES, SSA_INSTRUMENTS,
                                    SWE_SAMPLES, VEGETATION)
    longest = max(len(c) for c in (*_GROUND_CHOICES.values(), *_META_CHOICES.values(),
                                   SSA_INSTRUMENTS))
    for i in range(longest):
        def edit(p, i=i):
            for key, allowed in _GROUND_CHOICES.items():
                p["ground"][key] = allowed[i % len(allowed)]
            for key, allowed in _META_CHOICES.items():
                p["meta"][key] = allowed[i % len(allowed)]
            p["ssa_calibration"]["instrument"] = SSA_INSTRUMENTS[i % len(SSA_INSTRUMENTS)]
            p["ground"]["vegetation"] = list(VEGETATION)
            p["ground"]["swe_samples"] = [{"sample": s, "depth": 40, "swe": 120} for s in SWE_SAMPLES]
        r = client.post("/api/archive", json=pit(edit), headers=HEADERS)
        assert r.status_code == 200, r.get_json()


def test_survey_rows_take_no_serial_number():
    assert_refused(lambda p: p.__setitem__("instruments", [
        {"name": "Pit pictures", "sn": "CAM-7", "used": "Y"}]),
        "Survey/documentation row 1 cannot have a serial number.")


def test_ssa_measurements_need_the_ssa_row_marked_used():
    reading = {"height": 30, "ssa": 20, "grain_type": ""}
    text = "SSA measurements are recorded, but Instruments does not mark the SSA / NIR Box used."
    assert_refused(lambda p: p["ssa"].append(dict(reading)), text)
    assert_refused(lambda p: (p["ssa"].append(dict(reading)),
                              p["instruments"].append({**SSA_ROW_USED, "used": "N"})), text)
    # A height alone records nothing, so it says nothing about the instrument.
    r = client.post("/api/archive", json=pit(lambda p: p["ssa"].append({"height": 30})),
                    headers=HEADERS)
    assert r.status_code == 200, r.get_json()
    r = client.post("/api/archive", json=pit(lambda p: (p["ssa"].append(dict(reading)),
                                                         p["instruments"].append(SSA_ROW_USED))),
                    headers=HEADERS)
    assert r.status_code == 200, r.get_json()


def _template_values(section, name):
    """The values of a pick-one or pick-several group, in the template's order."""
    html = (ROOT / "cryopit/templates/sections" / section).read_text(encoding="utf-8")
    tags = re.findall(rf'<input[^>]*\bname="{re.escape(name)}"[^>]*>', html)
    return tuple(html_lib.unescape(re.search(r'value="([^"]*)"', t).group(1)) for t in tags)


def _select_values(section, select_id):
    html = (ROOT / "cryopit/templates/sections" / section).read_text(encoding="utf-8")
    body = re.search(rf'<select[^>]*id="{re.escape(select_id)}"[^>]*>(.*?)</select>', html, re.S).group(1)
    return tuple(v for v in re.findall(r'<option[^>]*value="([^"]*)"', body) if v)


def test_fixed_choices_match_the_form():
    from cryopit import repository as r
    for key, name in (("roughness", "gr"), ("canopy", "tc"), ("snow_cover", "scc"),
                      ("standing_water", "sw"), ("melt_evidence", "melt")):
        assert r._GROUND_CHOICES[key] == _template_values("03_ground.html", name), key
    assert r._GROUND_CONDITION_CHOICES == set(_template_values("03_ground.html", "gc"))
    for key, name in (("precip_rate", "pr"), ("precip_type", "pt"), ("sky", "sky"), ("wind", "wind")):
        assert r._WEATHER_CHOICES[key] == set(_template_values("02_weather.html", name)), key
    assert r._META_CHOICES["gps_uncertainty_unit"] == _select_values("01_identity.html", "gps-unc-unit")
    assert r.SSA_INSTRUMENTS == _select_values("08_ssa.html", "ssa-inst")
    form_io = (ROOT / "cryopit/static/js/50_form_io.js").read_text(encoding="utf-8")
    assert r.VEGETATION == tuple(re.findall(r"\{id:'v[a-z]',n:'([a-z]+)'\}", form_io))
    # parseZone() (30_coords.js) gives N or S for any zone letter; test_coords.mjs
    # checks it across the bands
    coords = (ROOT / "cryopit/static/js/30_coords.js").read_text(encoding="utf-8")
    assert "utm_hemisphere:zone?zone.hemi:''" in form_io \
        and "hemi:L==='S'||L<'N'?'S':'N'" in coords, "utm_hemisphere is no longer N or S"
    assert "coord_source:gv('utme')?'utm':'latlon'" in form_io
    assert r.SWE_SAMPLES == tuple(k.upper() for k in re.search(
        r"swe_samples:\[([^\]]*)\]\.map", form_io).group(1).replace("'", "").split(","))
    core = (ROOT / "cryopit/static/js/00_core.js").read_text(encoding="utf-8")
    assert f"n:'{r.SSA_CHECKLIST_ROW}'" in core
    assert f"_forceRow('{r.SSA_CHECKLIST_ROW}'" in (ROOT / "cryopit/static/js/10_instruments.js").read_text(encoding="utf-8")


def test_every_offered_dropdown_value_and_blank_are_accepted():
    from cryopit.repository import GRAIN_TYPES, HAND_HARDNESS, WETNESS
    def edit(p):
        p["stratigraphy"] = [
            {"top": 100 - i, "bottom": 99 - i, "gtype": g,
             "hardness": HAND_HARDNESS[i % len(HAND_HARDNESS)], "wetness": WETNESS[i % len(WETNESS)]}
            for i, g in enumerate(GRAIN_TYPES)]
        p["stratigraphy"].append({"top": 50, "bottom": 40, "gtype": "", "hardness": "", "wetness": None})
        p["ssa"] = [{"height": 30, "ssa": 20, "grain_type": "IFic"}]
        p["instruments"] = [SSA_ROW_USED]
    r = client.post("/api/archive", json=pit(edit), headers=HEADERS)
    assert r.status_code == 200, r.get_json()


def _form_list(name):
    src = (ROOT / "cryopit/static/js/00_core.js").read_text(encoding="utf-8")
    body = re.search(rf"const {name}=\[(.*?)\];", src, re.S).group(1)
    return tuple(re.findall(r"'([^']+)'", body))


def _form_grain_types():
    """The codes in the form's GRAINS, in the order its dropdowns list them."""
    src = (ROOT / "cryopit/static/js/00_core.js").read_text(encoding="utf-8")
    body = re.search(r"const GRAINS=(\[.*?\]);\n", src, re.S).group(1)
    return tuple(re.findall(r"'([A-Z]{2}(?:[a-z]{2})?)'", body))


def test_server_vocabularies_match_the_form_and_the_figure():
    """The server lists must be exactly what the form offers (and what the
    profile figure knows how to draw), in the same order."""
    import cryopit.plot as plot
    from cryopit import grains
    from cryopit.repository import GRAIN_TYPES, HAND_HARDNESS, WETNESS
    assert GRAIN_TYPES == _form_grain_types(), "server grain types differ from the form's GRAINS"
    assert len(GRAIN_TYPES) == 46
    assert set(GRAIN_TYPES) == set(grains.SYMBOLS), "a grain type the figure cannot draw"
    assert HAND_HARDNESS == _form_list("H"), "server hand hardness differs from the form's H list"
    assert WETNESS == _form_list("W"), "server wetness differs from the form's W list"
    assert tuple(plot.HH_ORDER) == HAND_HARDNESS, "profile figure hardness scale differs"
    assert set(plot.WET_COLOR) == set(WETNESS), "profile figure wetness colours differ"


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
