"""SnowEx-compatible CSV export.

One source of truth: `_build_csvs(payload)` turns a pit payload (the exact
shape the browser sends / sites.raw_json stores) into the seven CSV texts.
Both delivery paths — browser zip download and server-side archive folder —
run through it, so the files are byte-identical either way.

Files per pit, named by _fname() as
{CAMPAIGN}_{PitID}_{YYYYMMDD}_{parameter}_v01_0.csv:
    …_siteDetails_…            …_LWC_…
    …_temperature_…            …_stratigraphy_…
    …_density_…                …_SSA_…
    …_density_gap_filled_…     (derived; see docs/DENSITY.md)

Six files are the record of what was measured, a row's average beside its
readings, and in the LWC file each permittivity's liquid water content where
the sensor's formula is known (lwc.py). What is resolved from the density profile as a whole (the
gap-filled column, bulk density, SWE, coverage) is in density_gap_filled
alone, as SnowEx keeps its gap-filled density apart from the measurements.

Missing values are written as NO_DATA (-9999), and every file is written even
when nothing in it was measured: both are SnowEx conventions.
"""
import csv
import io
import json
import os
import zipfile

from . import __version__
from .density import (DEPTH_GRID_DZ_CM, EPS, METHOD_DEPTH_GRID_AVERAGING,
                      SRC_CLIPPED, SRC_MEASURED, SRC_OVERLAP, analyze,
                      column_value_over)
from .config import NO_DATA, campaign_for
from .fileutil import safe_name
from .lwc import LWC_FORMULAS, lwc_value

MANIFEST = "cryopit.json"           # a pit's record, in its own file (transfer.py)
DRAFT = "cryopit-pit-draft"         # what it says in the download of a pit that is not archived

PROFILES = (("a", "A"), ("b", "B"), ("c", "Extra"))
# One name per density column, the same in the measured and gap-filled files.
DENSITY_COLUMN = {"A": "Density Profile A (kg/m3)", "B": "Density Profile B (kg/m3)",
                  "Extra": "Extra Density (kg/m3)"}


def _c(v):
    """Cell value: NO_DATA for missing, verbatim otherwise (0 is a real value)."""
    if v is None or v == "":
        return NO_DATA
    return v


def _cm(v):
    """A computed height or length as a person writes it: 102, not 102.0."""
    if v is None:
        return NO_DATA
    v = round(float(v), 2)
    return int(v) if v.is_integer() else v


def _one_decimal(v):
    """A derived density, SWE or percentage, to one decimal."""
    return NO_DATA if v is None else round(v, 1)


def _serial(sn):
    """A serial number as text: "SN 0123". Bare, a spreadsheet opening the CSV
    reads it as a number or a date (0123 -> 123, 3-12 -> 12 March) and saves it
    so. The instrument rows say "Y (SN 0123)"."""
    sn = (sn or "").strip()
    if not sn:
        return NO_DATA
    return sn if sn.upper().startswith("SN") else f"SN {sn}"


def _iso_time(t):
    """Field times are entered as military HHMM ('0830'). CSV headers and time
    columns emit ISO HH:MM ('08:30') so downstream datetime parsers accept the
    composed '{date}T{time}'. Anything not exactly HHMM passes through as-is."""
    t = (t or "").strip()
    if len(t) == 4 and t.isdigit():
        return t[:2] + ":" + t[2:]
    return t


def _dt(m):
    """'YYYY-MM-DDTHH:MM' when the pit-open time exists, else just the date —
    never a dangling 'YYYY-MM-DDT'."""
    d = (m.get("date") or "").strip()
    t = _iso_time(m.get("pit_open_time"))
    return f"{d}T{t}" if (d and t) else d


def _hdr(m):
    """The shared '# ' comment block that opens every data CSV."""
    return [
        ["# Location", _c(m.get("location"))],
        ["# Site", _c(m.get("site"))],
        ["# PitID", _c(m.get("pit_id"))],
        ["# Date/Local Standard Time", _c(_dt(m))],
        ["# UTM Zone", f"{m.get('utm_zone_number') or ''}{m.get('utm_hemisphere') or ''}" or NO_DATA],
        ["# Easting", _c(m.get("utm_easting"))],
        ["# Northing", _c(m.get("utm_northing"))],
        ["# Latitude", _c(m.get("latitude"))],
        ["# Longitude", _c(m.get("longitude"))],
    ]


def _csv(rows):
    """Rows -> CSV text with CRLF line endings (RFC 4180 / Excel-friendly).
    The UTF-8 BOM is added at encode time by the zip/folder writers."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def _fname(m, kind):
    """{CAMPAIGN}_{PitID}_{YYYYMMDD}_{parameter}_v01_0.csv — the SnowEx-style
    convention documented in docs/STRUCTURE.md (restored from the original)."""
    camp = safe_name(campaign_for(m), "campaign")
    pid = safe_name(m.get("pit_id"), "pit")
    dstr = safe_name((m.get("date") or "").replace("-", ""), "nodate")
    return f"{camp}_{pid}_{dstr}_{kind}_v01_0.csv"


def _sortkey_interval(r):
    t = r.get("top"); return -(t if isinstance(t, (int, float)) else float("-inf"))


def _sortkey_height(r):
    h = r.get("height"); return -(h if isinstance(h, (int, float)) else float("-inf"))


def _density_at(dens_by_top, top):
    """The average density of the interval that starts at a height, to half a
    centimetre, the lower of two as near; None when none does. Heights used to
    be compared rounded, which gave a reading at 10.5 the density of the
    interval from 9.5: both round to 10. Mirrors _densityAt() in
    static/js/22_lwc.js."""
    near = min(dens_by_top, key=lambda t: (abs(t - top), t), default=None)
    return dens_by_top[near] if near is not None and abs(near - top) <= 0.5 else None


def _joined(values):
    """A list in one cell, its items separated by '; ' as everywhere in these
    files; NO_DATA when it is empty."""
    return "; ".join(str(v) for v in values or ()) or NO_DATA


def _source(row):
    """How a row of the resolved column came about, in words: the profiles
    measured on it, then what resolution did to it ("A+B measured, clipped,
    extended to 0"). An edge extension is read from the row's measured extent,
    as the profile figure draws it. A row filled rather than measured keeps
    its own wording ("gap-filled (neighbor-mean)")."""
    src = row["source"]
    if not src.startswith((SRC_MEASURED, SRC_OVERLAP)):
        return src
    named = (row.get("profs") or "").split("+")
    who = ("layer density" if named == ["layer"]
           else "+".join(label for _key, label in PROFILES if label in named))
    done = [f"{who} measured".lstrip()]
    if src.startswith(SRC_CLIPPED):
        done.append("clipped")
    if src.startswith(SRC_OVERLAP):
        done.append("overlap-averaged")
    ends = [end for end, past in (
        ("HS", row.get("meas_top", row["top"]) < row["top"] - EPS),
        ("0", row.get("meas_bottom", row["bottom"]) > row["bottom"] + EPS)) if past]
    if ends:
        done.append("extended to " + " and ".join(ends))
    return ", ".join(done)


def _build_csvs(payload):
    """payload -> {filename: csv_text} for all seven files. All interval and
    point series are written surface -> ground regardless of entry order."""
    m = payload.get("meta") or {}
    wx = payload.get("weather") or {}
    g = payload.get("ground") or {}
    out = {}

    # -- siteDetails ---------------------------------------------------------
    rows = _hdr(m) + [
        ["# Campaign", _c(campaign_for(m))],
        ["# Total Depth (cm)", _c(m.get("total_depth"))],
        ["# Elevation (m)", _c(m.get("elevation"))],
        ["# Slope (deg)", _c(m.get("slope_angle"))],
        ["# Recorded By", _c(m.get("recorded_by"))],
        ["# Surveyors", _c(m.get("surveyors"))],
        ["# GPS", _c(m.get("gps_device"))],
        ["# GPS Uncertainty",
            f"{m.get('gps_uncertainty')} {m.get('gps_uncertainty_unit') or 'm'}"
            if m.get("gps_uncertainty") is not None else NO_DATA],
        ["# LWC Instrument", _c(m.get("lwc_instrument"))],
        ["# LWC Instrument SN", _serial(m.get("lwc_device_sn"))],
        ["# Precipitation Rate", _joined(wx.get("precip_rate"))],
        ["# Precipitation Type", _joined(wx.get("precip_type"))],
        ["# Sky", _joined(wx.get("sky"))],
        ["# Wind", _joined(wx.get("wind"))],
        ["# Ground Condition", _joined(g.get("condition"))],
        ["# Ground Roughness", _c(g.get("roughness"))],
        ["# Tree Canopy", _c(g.get("canopy"))],
        ["# Snow Cover Condition", _c(g.get("snow_cover"))],
        ["# Standing Water", _c(g.get("standing_water"))],
        ["# Vegetation", _joined(g.get("vegetation"))],
        ["# Vegetation Height (cm)", _c(g.get("veg_height"))],
    ]
    # Interval board SWE block (samples A/B/C + melt evidence), as on the sheet
    for sm in (g.get("swe_samples") or []):
        rows.append([f"# Interval Board {sm.get('sample')} Depth (cm)", _c(sm.get("depth"))])
        rows.append([f"# Interval Board {sm.get('sample')} SWE (mm)", _c(sm.get("swe"))])
        rows.append([f"# Interval Board {sm.get('sample')} Density (kg/m3)", _c(sm.get("density"))])
    rows += [
        ["# Evidence of Melt (SWE loss)", _c(g.get("melt_evidence"))],
        ["# Density Cutter", _c(m.get("density_cutter"))],
        ["# Pit Comments", _c(m.get("comments"))],
        ["# Weather Comments", _c(m.get("comment_weather"))],
        ["# Hardness Notes", _c(m.get("comment_hardness"))],
        ["# Misc Notes", _c(m.get("comment_misc"))],
    ]
    # Instrument checklist as one summary row each. Missing/unanswered is
    # NO_DATA, never an invented N; Y and N remain explicit categorical values.
    for inst in (payload.get("instruments") or []):
        raw_used = inst.get("used")
        used = raw_used if raw_used in ("Y", "N") else NO_DATA
        sn = inst.get("sn") or ""
        val = str(used) + (f" ({_serial(sn)})" if used == "Y" and sn else "")
        rows.append([f"# Instrument: {inst.get('name')}", val])
    out[_fname(m, "siteDetails")] = _csv(rows)

    # -- temperature ---------------------------------------------------------
    # The profile's start and end times belong to the whole profile, so they
    # are header lines, not a column that is NO_DATA on every row but two.
    trows = sorted(
        (payload.get("temperature") or []),
        key=lambda r: (r.get("height") if r.get("height") is not None else -1e9),
        reverse=True)
    # A negative height is a reading taken BELOW the snow-ground interface —
    # that is a SOIL temperature, not a "ground" one. "Ground" is ambiguous in
    # a snow-pit file: it is also the name of the interface itself (height 0),
    # so "# Ground temperature: Yes" could be read as "there is a reading at the
    # base of the pack", which is the opposite of what it marks.
    # Marked in the header so the file says so itself — otherwise the only clue
    # is a negative number, which reads as a typo to anyone who did not take it.
    soil = [r for r in trows
            if isinstance(r.get("height"), (int, float)) and r["height"] < 0]
    rows = _hdr(m) + [
        ["# Temperature Start Time", _c(_iso_time(m.get("temp_time_start")))],
        ["# Temperature End Time", _c(_iso_time(m.get("temp_time_end")))],
        ["# Soil Temperature", "Yes" if soil else "No"],
    ]
    if soil:
        rows.append(["# Soil Temperature Depths (cm below snow-ground interface)",
                     _joined(abs(r["height"]) for r in soil)])
    rows.append(["# Height (cm)", "Temperature (deg C)"])
    for r in trows:
        rows.append([_c(r.get("height")), _c(r.get("temp"))])
    out[_fname(m, "temperature")] = _csv(rows)

    # -- density: the measurement record --------------------------------------
    def _avg(vals):
        # zero/negative densities are physically impossible and must never
        # pollute an average (they're also blocked by validation)
        vals = [v for v in vals if isinstance(v, (int, float)) and v > 0]
        return round(sum(vals) / len(vals), 1) if vals else None

    drows = sorted(payload.get("density") or [], key=_sortkey_interval)
    rows = _hdr(m) + [["# Top (cm)", "Bottom (cm)",
                       *(DENSITY_COLUMN[label] for _key, label in PROFILES),
                       "Avg Density (kg/m3)"]]
    dens_by_top = {}
    for r in drows:
        avg = _avg([r.get("a"), r.get("b"), r.get("c")])
        if r.get("top") is not None and avg is not None:
            dens_by_top[r["top"]] = avg
        rows.append([_c(r.get("top")), _c(r.get("bottom")),
                     _c(r.get("a")), _c(r.get("b")), _c(r.get("c")), _c(avg)])
    out[_fname(m, "density")] = _csv(rows)

    # -- density_gap_filled: everything derived from the density profile ------
    # The analysis-ready column, resolved by the pit's chosen method, and the
    # one place the derived values are written (docs/DENSITY.md). Each profile
    # column is that profile's own resolved column, so every cell is filled;
    # Source says how each row of the pit's column came about. A profile with
    # no readings is left out: there is nothing to resolve it from.
    dd = analyze(drows, m.get("total_depth"), payload.get("stratigraphy"),
                 method=m["density_resolution_method"])
    present = [label for _key, label in PROFILES if label in dd["profiles"]]
    rows = _hdr(m) + [
        ["# Density Resolution Method", dd["method"]],
        *([["# Density Grid Spacing (cm)", _cm(DEPTH_GRID_DZ_CM)]]
          if dd["method"] == METHOD_DEPTH_GRID_AVERAGING else []),
        ["# Derived By", f"CryoPit {__version__}"],
        ["# HS Used for Gap Filling (cm)", _cm(dd.get("hs"))],
        ["# Derived Bulk Density (kg/m3)", _one_decimal(dd["bulk"])],
        ["# Derived SWE (mm)", _one_decimal(dd["swe"])],
    ]
    if dd.get("layer_fallback"):
        rows.append(["# Density Source",
                     "per-layer densities (stratigraphy); no interval densities were measured"])
    for label in present:
        p = dd["profiles"][label]
        rows += [[f"# Measured Coverage {label} (%)", _one_decimal(p["coverage_pct"])],
                 [f"# Derived Bulk Density {label} (kg/m3)", _one_decimal(p["bulk"])],
                 [f"# Derived SWE {label} (mm)", _one_decimal(p["swe"])]]
    rows.append(["# Top (cm)", "Bottom (cm)", *(DENSITY_COLUMN[label] for label in present),
                 "Density (kg/m3)", "Source"])
    for r in dd["column"]:
        rows.append([
            _cm(r["top"]), _cm(r["bottom"]),
            # Each profile's own resolved column over this row of the pit's
            # column, so its geometry always agrees with the pit's.
            *(_one_decimal(column_value_over(dd["profiles"][label]["column"],
                                             r["top"], r["bottom"]))
              for label in present),
            _one_decimal(r["value"]), _source(r)])
    out[_fname(m, "density_gap_filled")] = _csv(rows)

    # -- LWC ---------------------------------------------------------------
    # Avg Density is joined from the density interval with the same top, when
    # one exists — the crews measure both on the same grid.
    # LWC-vol is worked out from each permittivity and that density with the
    # formula of the sensor §6 names (lwc.py); none chosen, none worked out.
    # Beyond the sensor's range it is -9999, as the Range line says.
    sensor = m.get("lwc_instrument") or ""
    formula, _, most = LWC_FORMULAS.get(sensor, (NO_DATA, None, None))
    rows = _hdr(m) + [["# LWC-vol Formula", formula],
                      ["# LWC-vol Range", f"0-{most:g} %, -9999 above it" if most else NO_DATA],
                      ["# Top (cm)", "Bottom (cm)", "Avg Density (kg/m3)",
                       "Permittivity A", "Permittivity B", "LWC-vol A (%)", "LWC-vol B (%)"]]
    for r in sorted(payload.get("lwc") or [], key=_sortkey_interval):
        top = r.get("top")
        avg = _density_at(dens_by_top, top) if top is not None else None
        rows.append([_c(top), _c(r.get("bottom")), _c(avg),
                     _c(r.get("a")), _c(r.get("b")),
                     *(_one_decimal(lwc_value(sensor, r.get(k), avg)) for k in ("a", "b"))])
    out[_fname(m, "LWC")] = _csv(rows)

    # -- stratigraphy ---------------------------------------------------------
    # A layer's density readings (§7's optional ρA and ρB) and their mean, the
    # value the profile figure uses, as the density file writes each profile
    # and the average. The columns are ALWAYS present (-9999 when not
    # measured) so parsers never see a schema that changes between pits.
    rows = _hdr(m) + [["# Top (cm)", "Bottom (cm)",
                       "Grain Size min (mm)", "Grain Size max (mm)", "Grain Size avg (mm)",
                       "Grain Type", "Hand Hardness", "Manual Wetness",
                       "Density A (kg/m3)", "Density B (kg/m3)", "Avg Density (kg/m3)",
                       "Comments"]]
    for r in sorted(payload.get("stratigraphy") or [], key=_sortkey_interval):
        rows.append([_c(r.get("top")), _c(r.get("bottom")),
                     _c(r.get("gmin")), _c(r.get("gmax")), _c(r.get("gavg")),
                     _c(r.get("gtype")), _c(r.get("hardness")), _c(r.get("wetness")),
                     _c(r.get("layer_density_a")), _c(r.get("layer_density_b")),
                     _one_decimal(r.get("layer_density")), _c(r.get("comments"))])
    out[_fname(m, "stratigraphy")] = _csv(rows)

    # -- SSA ---------------------------------------------------------------
    sc = payload.get("ssa_calibration") or {}
    rows = _hdr(m) + [
        ["# SSA Instrument", _c(sc.get("instrument"))],
        ["# SSA Operator", _c(sc.get("operator"))],
        ["# Calibration Time", _c(_iso_time(sc.get("measured_at")))],
        ["# Spectralon Levels", _joined(sc.get("spectralon"))],
        ["# Calibration Values (V)", _joined(sc.get("calib_values"))],
        ["# Calibration Notes", _c(sc.get("notes"))],
        ["# Height (cm)", "Signal (V)", "Reflectance (%)", "SSA (m2/kg)",
         "Grain Type", "Comments"],
    ]
    for r in sorted(payload.get("ssa") or [], key=_sortkey_height):
        rows.append([_c(r.get("height")), _c(r.get("signal")),
                     _c(r.get("reflectance")), _c(r.get("ssa")),
                     _c(r.get("grain_type")), _c(r.get("comments"))])
    out[_fname(m, "SSA")] = _csv(rows)
    return out


def export_from_payload(payload):
    """Browser payload -> {filename: csv_text}."""
    return _build_csvs(payload)


def write_zip_to_path(csvs, output_path, extras=None, uploads=None):
    """Write the ZIP of a pit that is not archived directly to ``output_path``.

    The member layout intentionally mirrors the archive folder: CSVs under
    ``csv/``, binary extras (profile PNG/PDF) under their supplied names, and
    already-uploaded field documents under ``uploads/``. CSVs are UTF-8 with
    BOM so Excel opens degree signs correctly.

    Writing to a file path rather than ``io.BytesIO`` keeps ZIP payload size
    from becoming Python-process memory usage. Where a pit's own file has its
    record, this one only says that it is a draft.
    """
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(MANIFEST, json.dumps({"format": DRAFT}) + "\n")
        for name, text in csvs.items():
            z.writestr(f"csv/{name}", text.encode("utf-8-sig"))
        for name, blob in (extras or {}).items():
            z.writestr(name, blob)
        for arcname, path in (uploads or {}).items():
            z.write(path, arcname)


def save_csvs_at_folder(csvs, folder):
    """Write the seven CSVs into ``folder/csv`` and return their count.

    ``folder`` is an already-resolved trusted server path. Archive staging uses this so its private directory can
    live beneath ``EXPORT_DIR/.staging`` without sanitizing the separators away.
    """
    csvdir = os.path.join(folder, "csv")
    os.makedirs(csvdir, exist_ok=True)
    n = 0
    for name, text in csvs.items():
        safe = safe_name(os.path.splitext(name)[0], "file") + ".csv"
        with open(os.path.join(csvdir, safe), "w", encoding="utf-8-sig", newline="") as f:
            f.write(text)
        n += 1
    return n
