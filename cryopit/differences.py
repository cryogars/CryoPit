"""Where two versions of a pit differ, line by line, in the words of the form.

For someone who has to say which one counts, on a pit that was changed on two
computers (receive.py). A row of a table is one line, found by where it is in
the snow, not by its number: a layer added on top moves all the others.
"""
from __future__ import annotations

from .repository import _interval_place, _is_number, _num_text

_META = (
    ("location", "Location", ""), ("site", "Site", ""), ("date", "Date", ""), ("campaign", "Campaign", ""),
    ("pit_id", "Pit ID", ""), ("total_depth", "Total depth", " cm"), ("pit_open_time", "Pit open", ""),
    ("slope_angle", "Slope", "°"), ("recorded_by", "Recorded by", ""), ("surveyors", "Field observers", ""),
    ("gps_device", "GPS device", ""), ("gps_uncertainty", "GPS uncertainty", ""), ("elevation", "Elevation", " m"),
    ("latitude", "Latitude", ""), ("longitude", "Longitude", ""), ("utm_easting", "UTM Easting", ""),
    ("utm_northing", "UTM Northing", ""), ("utm_zone_number", "UTM zone", ""), ("comments", "Pit notes", ""),
    ("comment_weather", "Weather notes", ""), ("temp_time_start", "Temperature start", ""),
    ("temp_time_end", "Temperature end", ""), ("density_cutter", "Density cutter", ""),
    ("density_resolution_method", "Density method", ""), ("lwc_instrument", "LWC instrument", ""),
    ("lwc_device_sn", "LWC serial no.", ""), ("comment_hardness", "Hardness notes", ""),
    ("comment_misc", "Other notes", ""), ("figure_title", "Figure title", ""))
_WEATHER = (("precip_rate", "Precipitation rate", ""), ("precip_type", "Precipitation type", ""),
            ("sky", "Sky", ""), ("wind", "Wind", ""))
_GROUND = (("condition", "Ground condition", ""), ("roughness", "Ground roughness", ""),
           ("snow_cover", "Snow cover condition", ""), ("canopy", "Tree canopy", ""),
           ("standing_water", "Standing water", ""), ("vegetation", "Vegetation", ""),
           ("veg_height", "Veg. height", " cm"), ("melt_evidence", "Evidence of melt", ""))
_CALIBRATION = (("instrument", "SSA instrument", ""), ("operator", "SSA operator", ""),
                ("measured_at", "SSA calibration time", ""), ("spectralon", "Spectralon levels", ""),
                ("calib_values", "Calibration values", " V"), ("notes", "Calibration notes", ""))
# section, how its rows are called, and what each says: (keys, unit)
_TABLES = (
    ("temperature", "Temperature at", ((("temp",), " °C"),)),
    ("density", "Density", ((("a", "b", "c"), " kg/m³"),)),
    ("lwc", "Permittivity", ((("a", "b"), ""),)),
    ("stratigraphy", "Layer", ((("gtype",), ""), (("gmin", "gmax"), " mm"), (("hardness",), ""),
                               (("wetness",), ""), (("layer_density_a", "layer_density_b"), " kg/m³"),
                               (("comments",), ""))),
    ("ssa", "SSA at", ((("signal",), " V"), (("reflectance",), " %"), (("ssa",), " m²/kg"),
                       (("grain_type",), ""), (("comments",), ""))))


def _text(value, unit="", joint=", "):
    if isinstance(value, (list, tuple)):
        return joint.join(filter(None, map(_text, value))) + (unit if value else "")
    if value is None or isinstance(value, bool):
        return ""
    text = _num_text(value) if _is_number(value) else str(value).strip()
    return text + unit if text else ""


def _lines(payload):
    """{(where it comes in the form, what it is): what it says}"""
    lines = {}

    def put(place, what, text):
        while (place, what) in lines:       # two rows of the same heights
            what += "'"
        if text:
            lines[place, what] = text
    parts = ((payload.get("meta"), _META), (payload.get("weather"), _WEATHER),
             (payload.get("ground"), _GROUND), (payload.get("ssa_calibration"), _CALIBRATION))
    for number, (part, fields) in enumerate(parts):
        for n, (key, what, unit) in enumerate(fields):
            unit = f" {(part or {}).get('gps_uncertainty_unit') or 'm'}" if key == "gps_uncertainty" else unit
            put((number, n), what, _text((part or {}).get(key), unit))
    for sample in (payload.get("ground") or {}).get("swe_samples") or []:
        put((4, 0), f"Interval board {_text(sample.get('sample'))}", ", ".join(filter(None, (
            _text(sample.get("depth"), " cm"), _text(sample.get("swe"), " mm"),
            _text(sample.get("density"), " kg/m³")))))
    for number, (section, what, says) in enumerate(_TABLES, 5):
        for row in payload.get(section) or []:
            top = row.get("height", row.get("top"))
            place = _text(top) or "?"
            if "top" in row:
                place = _interval_place(top, row.get("bottom"))
            put((number, -top if _is_number(top) else 0), f"{what} {place} cm", ", ".join(filter(None, (
                _text([row[k] for k in keys if row.get(k) is not None], unit, "–" if "gmin" in keys else ", ")
                for keys, unit in says))) or "–")
    for tool in payload.get("instruments") or []:
        used = {"Y": "Yes", "N": "No"}.get(tool.get("used"), "")
        put((10, 0), _text(tool.get("name")), ", ".join(filter(None, (used, _text(tool.get("sn"))))))
    return lines


def differences(here, there):
    """[{"what", "here", "there"}] of two records, in the order of the form."""
    ours, theirs = _lines(here), _lines(there)
    return [{"what": line[1], "here": ours.get(line, ""), "there": theirs.get(line, "")}
            for line in sorted({**ours, **theirs}, key=lambda line: line[0])
            if ours.get(line) != theirs.get(line)]
