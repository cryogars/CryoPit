"""CryoPit under load: many realistic pits, then requests no form would send.

    python3 tests/stress.py                  # 300 pits, 800 broken requests: ~4 minutes
    python3 tests/stress.py --pits 1000      # before a release: ~10 minutes
    python3 tests/stress.py --seed 7 --report stress.json

It starts its own CryoPit on a free port, with a new data folder in the
system's temporary folder (never yours), and stops it at the end. It is not
part of run_all.sh: it takes minutes, and its pits are random. The same
seed makes the same pits and requests, so a finding can be reproduced.

1. Pits. Random valid pits of seven kinds (full, quick, deep, shallow,
   sparse, depth grid, decimal heights), eight at a time, as the form sends
   them. Each is archived, its seven CSVs are read back and compared with
   what was sent, its figures are checked, and it is reopened and compared.
   Some are edited and archived again, previewed, or copied to send.
2. Home. The list pages through every pit once, newest first; search finds
   pits by Pit ID and by site; odd queries ('%', quotes, NUL) are answered.
3. Broken requests. Each breaks one thing in a valid pit: a number that is
   text or out of range, text no field can hold, an impossible interval,
   date or time, an odd Pit ID or site_id, a choice the form does not offer,
   a contradictory checklist, the wrong structure. Each must be refused
   with a message, or saved where it is merely odd: never a server error,
   never slow, never a file outside the exports folder.
4. The server's log holds no error.

Anything else is a finding. Findings are printed with examples, the run
exits with status 1, and the data folder is kept for a look.
"""
import argparse
import csv
import io
import json
import math
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
try:
    # The app's own lists and limits, so the pits stay what the form sends as
    # the form changes. Importing reads the configuration and writes nothing.
    from cryopit.repository import (GRAIN_TYPES, HAND_HARDNESS, LWC_CHECKLIST_ROW, LWC_INSTRUMENTS,
                                    NUMBER_LIMIT, SSA_CHECKLIST_ROW, SSA_INSTRUMENTS, SWE_SAMPLES,
                                    VEGETATION, WETNESS, _GROUND_CHOICES, _GROUND_CONDITION_CHOICES,
                                    _META_CHOICES, _TASK_CHECKLIST_NAMES, _WEATHER_CHOICES)
    from cryopit.text_limits import NAME_MAX, NOTE_MAX, TEXT_MAX
except ImportError as exc:
    raise SystemExit(f"{exc}\nRun it with the Python CryoPit's packages are installed in, "
                     "such as .venv/bin/python.")


def _form_instruments():
    """The checklist rows the form always sends, in its order (INST in
    00_core.js). "Other" is a write-in, sent only once it has a name."""
    core = (ROOT / "cryopit/static/js/00_core.js").read_text(encoding="utf-8")
    block = core.split("const INST=[", 1)[1].split("];", 1)[0]
    return [n for n in re.findall(r"\{n:'([^']+)'", block) if n != "Other"]


INSTRUMENTS = _form_instruments()
LOCATIONS = ["Grand Mesa", "Boise River Basin", "Senator Beck", "Fraser", "Cameron Pass", "Banner Summit"]
# Real names, and text that trips up CSVs, spreadsheets and HTML.
SITES = ["Upper Ridge", "Bench", "Lower Meadow", "Aspen Gap", "North Bowl", "Skyway", "Mesa West",
         "Café Ridge", "Ñandú Flats", "北海道 Site 3", "O'Brien's Bowl", 'Site "A", East', "=SUM(A1:A9)",
         "+1 ridge", "@corner", "a,b;c|d", "🏔️ Peak", "Back\\slash", "<b>bold</b>", "S" * 120]
PEOPLE = ["A. Marshall", "B. Lee", "C. Díaz", "Zoë Ng", "José Núñez", "D'Arcy O'Neil", "李雷", "E. Smith-Jones"]
# For the four comment boxes, which take line breaks.
NOTES = ["", "", "", "wind crust at base", "Wind crust at 62 cm; pit wall shaded.", 'quote "here", comma',
         "line one\nline two", "line one\r\nline two\r\n", "=1+2", "-40 at surface?", "tab\there",
         "emoji ❄️🌨️", "ünïcödé ✓", "semi;colon", "x" * 2000, "  padded  "]
# For one-line fields: an <input> drops line breaks and stops at TEXT_MAX.
LINES = [t for t in NOTES if not re.search(r"[\r\n]", t) and len(t) <= TEXT_MAX] + ["y" * TEXT_MAX]
# With eight pits at once, an archive took about 3 s and at most 5 s when
# this was written, and a refusal under 4 s. Twice that is slow.
SLOW_SECONDS = 10

lock = threading.Lock()
counts = Counter()
found = Counter()               # finding -> how many times
findings = defaultdict(list)    # finding -> its first six examples
timings = defaultdict(list)     # what -> seconds
BASE = EXPORTS = None           # set by main()
SEED = 1
_token = None
# No proxy for this machine: a system HTTP proxy would answer for, or
# refuse, 127.0.0.1.
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def count(key, n=1):
    with lock:
        counts[key] += n


def find(what, /, **example):       # an example may have a "what" or a "kind" of its own
    with lock:
        found[what] += 1
        if len(findings[what]) < 6:
            findings[what].append(example)


# -- HTTP ------------------------------------------------------------------

def token():
    global _token
    with lock:
        if _token is None:
            with _direct.open(BASE + "/api/csrf-token", timeout=30) as resp:
                _token = json.loads(resp.read())["token"]
        return _token


def req(method, path, body=None, raw=False, timeout=300):
    """(status, parsed JSON), or with raw (status, bytes). 599: no answer."""
    data = None if body is None else json.dumps(body, allow_nan=True).encode()
    r = urllib.request.Request(BASE + path, data=data, method=method)
    if body is not None:
        r.add_header("Content-Type", "application/json")
    if method != "GET":
        r.add_header("X-CryoPit-CSRF", token())
    try:
        with _direct.open(r, timeout=timeout) as resp:
            status, out = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        status, out = e.code, e.read()
    except Exception as e:           # connection reset, timeout
        return (599, repr(e).encode()) if raw else (599, {"_exc": repr(e)})
    if raw:
        return status, out
    try:
        return status, json.loads(out)
    except ValueError:
        return status, {"_raw": out[:300].decode("utf-8", "replace")}


# -- pits as the form sends them --------------------------------------------

def hhmm(rng, lo=6, hi=17):
    return f"{rng.randint(lo, hi):02d}{rng.randint(0, 59):02d}"


def maybe(rng, p, v):
    return v if rng.random() < p else None


def gen_pit(rng, idx):
    kind = rng.choices(["full", "quick", "deep", "shallow", "sparse", "grid", "decimal"],
                       [30, 18, 10, 6, 10, 16, 10])[0]
    hs = {"full": rng.randint(40, 250), "quick": rng.randint(30, 200), "deep": rng.randint(300, 800),
          "shallow": rng.randint(3, 15), "sparse": rng.randint(20, 300), "grid": rng.randint(50, 220),
          "decimal": round(rng.uniform(25, 180), rng.choice([1, 2]))}[kind]
    d = date(2024, 10, 1) + timedelta(days=rng.randint(0, 1000))
    t0 = rng.randint(7, 15)
    people = rng.sample(PEOPLE, rng.randint(1, 3))
    utm = rng.random() < .5
    m = {
        "pit_id": f"ST{idx:05d}{d:%Y%m%d}", "no_instruments": False, "no_tasks": False,
        "figure_title": rng.choice([None, None, None, "Café ❄️ profile", 'A "quoted", title']),
        "location": rng.choice(LOCATIONS), "site": rng.choice(SITES),
        "campaign": f"WY{d.year + 1 if d.month >= 10 else d.year}",
        "total_depth": hs,
        "utm_easting": rng.randint(200000, 800000) if utm else None,
        "utm_northing": rng.randint(3500000, 5500000) if utm else None,
        "utm_zone_number": rng.randint(10, 19) if utm else None,
        "utm_hemisphere": "N" if utm else "",
        "latitude": round(rng.uniform(36, 48), 5), "longitude": round(rng.uniform(-120, -104), 5),
        "coord_source": "utm" if utm else "latlon",
        "elevation": maybe(rng, .8, rng.randint(800, 4000)), "slope_angle": maybe(rng, .7, rng.randint(0, 40)),
        "recorded_by": people[0], "surveyors": "; ".join(people),
        "date": d.isoformat(), "pit_open_time": f"{t0:02d}{rng.randint(0, 59):02d}",
        "temp_time_start": "", "temp_time_end": "",
        "gps_device": rng.choice(["", "Garmin GPSMAP 66", "iPhone"]),
        "gps_uncertainty": maybe(rng, .6, rng.randint(1, 15)),
        "gps_uncertainty_unit": rng.choice(_META_CHOICES["gps_uncertainty_unit"]),
        "lwc_instrument": "", "lwc_device_sn": "",
        "density_cutter": rng.choice(["", "100 cc", "250 cc", "100 cc; 250 cc", "1000 cc", "100 cc; 250 cc; 1000 cc"]),
        "density_resolution_method": "depth_grid_averaging" if kind == "grid" else
        rng.choice(["interval_precedence", "depth_grid_averaging"]),
        "comments": rng.choice(NOTES), "comment_weather": rng.choice(NOTES[:8]),
        "comment_hardness": "", "comment_misc": rng.choice(NOTES[:6]),
    }
    vegetation = rng.sample(VEGETATION, rng.randint(0, 2))
    p = {"site_id": None, "meta": m,
         "weather": {k: (["None"] if k.startswith("precip") and rng.random() < .4 else
                         rng.sample(sorted(v - {"None"}), rng.randint(0, 2)))
                     for k, v in _WEATHER_CHOICES.items()},
         "ground": {"condition": rng.sample(sorted(_GROUND_CONDITION_CHOICES), rng.randint(0, 2)),
                    **{k: rng.choice(("",) + v) for k, v in _GROUND_CHOICES.items()},
                    "vegetation": [v for v in VEGETATION if v in vegetation],
                    "veg_height": maybe(rng, .4, rng.randint(0, 80)), "swe_samples": []},
         "temperature": [], "density": [], "lwc": [], "stratigraphy": [], "ssa": [],
         "instruments": [{"name": n, "sn": "", "used": rng.choice([None, "N", "Y"])} for n in INSTRUMENTS],
         "ssa_calibration": {"instrument": "", "operator": "", "spectralon": [], "calib_values": [],
                             "measured_at": "", "notes": ""},
         "attachment_manifest": []}
    if rng.random() < .2:           # the write-in row
        p["instruments"].append({"name": "Avalanche probe", "sn": "", "used": rng.choice(["N", "Y"])})
    for inst in p["instruments"]:
        # serials only where the form has the field: a used, non-task row
        if inst["used"] == "Y" and inst["name"] not in _TASK_CHECKLIST_NAMES and rng.random() < .4:
            inst["sn"] = f"SN-{rng.randint(1, 9999)}"
    sections = {"strat", "dens", "temp", "lwc", "ssa", "swe"}
    if kind == "sparse":
        sections = set(rng.sample(sorted(sections), rng.randint(0, 2)))
    elif kind == "quick":
        sections = {"strat", "temp"}
    elif kind == "shallow":
        sections = {"strat", "temp", "dens"}
    else:
        sections = {s for s in sections if s in ("strat", "dens", "temp") or rng.random() < .35}
    dec = 1 if kind == "decimal" else 0

    def h(v):
        return round(v, dec) if dec else int(round(v))

    if "strat" in sections:
        n = {"deep": rng.randint(30, 80), "shallow": rng.randint(1, 2)}.get(kind, rng.randint(1, 18))
        inner = sorted({h(rng.uniform(0.5, hs - 0.5)) for _ in range(n - 1)} - {0, hs}, reverse=True) if hs > 1 else []
        bounds = [hs] + [b for b in inner if 0 < b < hs] + [0]
        for top, bottom in zip(bounds, bounds[1:]):
            gmin = maybe(rng, .6, round(rng.uniform(0.1, 2), 1))
            gmax = round(gmin + rng.uniform(0, 3), 1) if gmin is not None and rng.random() < .8 else None
            la = maybe(rng, .25, rng.randint(80, 550))
            lb = rng.randint(80, 550) if la is not None and rng.random() < .7 else None
            p["stratigraphy"].append({
                "top": top, "bottom": bottom, "gmin": gmin, "gmax": gmax,
                "gavg": round((gmin + gmax) / 2, 2) if gmax is not None else None,
                "gtype": rng.choice(GRAIN_TYPES + ("",) * 4), "hardness": rng.choice(HAND_HARDNESS + ("",)),
                "wetness": rng.choice(WETNESS + ("",)), "layer_density_a": la, "layer_density_b": lb,
                "layer_density": (la + lb) / 2 if lb is not None else la,
                "comments": rng.choice(LINES)})
    if "dens" in sections and hs >= 3:
        step = rng.choice([10, 10, 5]) if hs >= 20 else max(1, int(hs // 2))
        offset_b = rng.random() < .4
        top = hs if rng.random() < .5 else h(hs - rng.uniform(0, min(step, hs / 2)))
        if rng.random() < .1:
            top = h(hs + rng.uniform(0.5, 9.5))          # warns: above the surface
        rows, t = [], top
        while t - step >= 0:
            depth = hs - t
            a = maybe(rng, .9, int(150 + depth * rng.uniform(0.8, 2.2) + rng.randint(-20, 20)))
            b = None if offset_b else maybe(rng, .7, int(150 + depth * 1.5 + rng.randint(-25, 25)))
            if a is None and b is None:
                a = 200
            rows.append({"top": t, "bottom": h(t - step), "a": None if a is None else min(max(a, 40), 600),
                         "b": None if b is None else min(max(b, 40), 600), "c": None})
            if offset_b and t - step - step / 2 >= 0:      # profile B half a cutter lower
                bt = h(t - step / 2)
                rows.append({"top": bt, "bottom": h(bt - step), "a": None,
                             "b": min(600, int(160 + (hs - bt) * 1.5)), "c": None})
            t = h(t - step)
        for _ in range(rng.choice([0, 0, 1, 2, 3])):
            et = h(rng.uniform(step, max(step, hs)))
            if et - step >= 0:
                rows.append({"top": et, "bottom": h(et - step), "a": None, "b": None, "c": rng.randint(100, 500)})
        rows.sort(key=lambda r: (-r["top"], -r["bottom"]))
        p["density"] = rows
    if "temp" in sections:
        step = 10 if hs > 40 else 5 if hs > 10 else 1
        hts = list(range(int(hs) - int(hs) % step, -1, -step)) if hs >= 1 else [0]
        if rng.random() < .3:
            hts += [-5] + ([-10] if rng.random() < .5 else [])     # soil readings
        if dec and hts and rng.random() < .5:
            hts[0] = round(hts[0] - 0.5, 1) if hts[0] >= 1 else hts[0]
        surface = rng.uniform(-25, -2)
        p["temperature"] = [{"height": x, "temp": round(min(0.0, surface + (hs - x) / max(hs, 1) * -surface
                                                         + rng.uniform(-0.4, 0.4)), 1)} for x in hts]
        m["temp_time_start"] = f"{t0:02d}{rng.randint(0, 29):02d}"
        m["temp_time_end"] = f"{t0 + 1:02d}{rng.randint(0, 59):02d}"
    if "lwc" in sections and hs >= 20:
        m["lwc_instrument"] = rng.choice(LWC_INSTRUMENTS)
        m["lwc_device_sn"] = rng.choice(["", f"{rng.randint(1, 999):04d}"])
        # the form sets §9's Digital LWC row to Yes, with §6's serial
        next(r for r in p["instruments"] if r["name"] == LWC_CHECKLIST_ROW).update(
            used="Y", sn=m["lwc_device_sn"])
        t = int(hs) - int(hs) % 10
        while t - 10 >= 0:
            p["lwc"].append({"top": t, "bottom": t - 10, "a": round(rng.uniform(1.2, 2.2), 2),
                             "b": maybe(rng, .7, round(rng.uniform(1.2, 2.2), 2))})
            t -= 10
    if "ssa" in sections and hs >= 10:
        hts = sorted({h(rng.uniform(1, hs)) for _ in range(rng.randint(1, 12))}, reverse=True)
        p["ssa"] = [{"height": x, "signal": round(rng.uniform(0.1, 1.5), 3), "reflectance": round(rng.uniform(10, 95), 1),
                     "ssa": round(rng.uniform(5, 80), 1), "grain_type": rng.choice(GRAIN_TYPES + ("",) * 6),
                     "comments": rng.choice(LINES)} for x in hts]
        # the form sets the SSA / NIR Box row to Yes while §8 holds readings
        next(r for r in p["instruments"] if r["name"] == SSA_CHECKLIST_ROW)["used"] = "Y"
        p["ssa_calibration"] = {"instrument": rng.choice(SSA_INSTRUMENTS), "operator": rng.choice(PEOPLE),
                                "spectralon": [5, 25, 50, 99],
                                "calib_values": [round(rng.uniform(.05, .2), 2), .42, .88, 1.71],
                                "measured_at": hhmm(rng), "notes": rng.choice(LINES[:6])}
    if "swe" in sections:
        p["ground"]["swe_samples"] = [{"sample": s, "depth": h(hs - rng.uniform(0, 3)),
                                       "swe": rng.randint(10, 1500), "density": rng.randint(100, 500)}
                                      for s in SWE_SAMPLES[:rng.randint(1, 3)]]
    return kind, p


# -- what an archived pit must look like ------------------------------------

FILES = ["density_gap_filled", "density", "siteDetails", "stratigraphy", "temperature", "LWC", "SSA"]
JUNK = {"nan", "NaN", "None", "null", "undefined", "inf", "-inf", "Infinity", "-Infinity", "[object Object]"}
NUMERIC_UNITS = ("(cm)", "(kg/m3)", "(deg C)", "(%)", "(mm)", "(V)", "(m2/kg)", "Permittivity")
# CSV column -> payload field, per file.
COLUMNS = {
    "stratigraphy": ("stratigraphy", [("Top (cm)", "top"), ("Bottom (cm)", "bottom"),
                                      ("Grain Size min (mm)", "gmin"), ("Grain Size max (mm)", "gmax"),
                                      ("Grain Type", "gtype"), ("Hand Hardness", "hardness"),
                                      ("Manual Wetness", "wetness"), ("Density A (kg/m3)", "layer_density_a"),
                                      ("Density B (kg/m3)", "layer_density_b"),
                                      ("Avg Density (kg/m3)", "layer_density"), ("Comments", "comments")]),
    "temperature": ("temperature", [("Height (cm)", "height"), ("Temperature (deg C)", "temp")]),
    "density": ("density", [("Top (cm)", "top"), ("Bottom (cm)", "bottom"),
                            ("Density Profile A (kg/m3)", "a"), ("Density Profile B (kg/m3)", "b"),
                            ("Extra Density (kg/m3)", "c")]),
    "LWC": ("lwc", [("Top (cm)", "top"), ("Bottom (cm)", "bottom"), ("Permittivity A", "a"),
                    ("Permittivity B", "b")]),
    "SSA": ("ssa", [("Height (cm)", "height"), ("Signal (V)", "signal"), ("Reflectance (%)", "reflectance"),
                    ("SSA (m2/kg)", "ssa"), ("Grain Type", "grain_type"), ("Comments", "comments")]),
}


def blank(v):
    return v is None or (isinstance(v, str) and not v.strip())


def numeq(a, b, tol=0.006):
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return False


def inside_exports(folder):
    try:
        Path(folder).resolve().relative_to(EXPORTS.resolve())
        return True
    except ValueError:
        return False


def bare_line_feed(text):
    """True when a row ends in LF alone. Rows end in CRLF; a lone LF may
    only sit inside a quoted value, such as a comment."""
    quoted, prev = False, ""
    for ch in text:
        if ch == '"':
            quoted = not quoted
        elif ch == "\n" and not quoted and prev != "\r":
            return True
        prev = ch
    return False


def parse(text):
    """(header lines, column names, rows), or None when a '#' line follows a row."""
    meta, header, data = {}, None, []
    for r in csv.reader(io.StringIO(text, newline="")):
        if r and r[0].startswith("#"):
            if data:
                return None
            header = [r[0][1:].strip()] + r[1:]
            if len(r) == 2:
                meta[r[0][1:].strip()] = r[1]
        elif r:
            data.append(r)
    return meta, header, data


def check_pit(i, kind, p, r, stage):
    folder = Path(r.get("folder") or "")
    if not inside_exports(folder):
        find("export folder outside the exports folder", i=i, stage=stage, folder=str(folder))
        return
    csvs = sorted((folder / "csv").glob("*.csv"))
    files = {next((k for k in FILES if f"_{k}_v" in f.name), f.name): f for f in csvs}
    if len(csvs) != len(FILES) or sorted(files) != sorted(FILES):
        find("wrong set of CSVs", i=i, kind=kind, stage=stage, got=[f.name for f in csvs])
    tables = {}
    for key, f in files.items():
        raw = f.read_bytes()
        if not raw.startswith(b"\xef\xbb\xbf"):
            find("CSV without a byte-order mark", file=f.name)
        text = raw.decode("utf-8-sig")
        if bare_line_feed(text):
            find("CSV row ending in LF alone", file=f.name)
        parsed = parse(text)
        if parsed is None:
            find("'#' line after the table began", file=f.name)
            continue
        meta, header, data = parsed
        if header is None:
            find("CSV without column names", file=f.name)
            continue
        tables[key] = (header, data, f.name)
        if any(len(row) != len(header) for row in data):
            find("CSV row length differs from its header", file=f.name, header=header)
        for row in data:
            for col, v in zip(header, row):
                if v.strip() in JUNK:
                    find("junk token in a CSV", file=f.name, col=col, value=v)
                if any(u in col for u in NUMERIC_UNITS) and col not in ("Source", "Comments"):
                    try:
                        float(v)
                    except ValueError:
                        find("text in a numeric CSV column", file=f.name, col=col, value=v[:60])
        for k, v in meta.items():
            # "None" is a precipitation choice, not a missing value
            if v.strip() in JUNK and not (v.strip() == "None" and k.startswith("Precipitation")):
                find("junk token in a CSV header line", file=f.name, key=k, value=v)
    compare_rows(p, tables, stage)
    figs = sorted((folder / "figures").glob("*")) if (folder / "figures").exists() else []
    if r.get("has_png"):
        png = [f for f in figs if f.suffix == ".png"]
        pdf = [f for f in figs if f.suffix == ".pdf"]
        if len(png) != 1 or not png[0].read_bytes().startswith(b"\x89PNG"):
            find("PNG missing or broken", i=i, figs=[f.name for f in figs])
        if not r.get("has_pdf") or len(pdf) != 1 or not pdf[0].read_bytes().startswith(b"%PDF-"):
            find("PDF missing or broken", i=i, figs=[f.name for f in figs])
    elif any(p.get(s) for s in ("stratigraphy", "density", "temperature")):
        find("no figure for a pit with data", i=i, kind=kind, stage=stage)
    elif figs:
        find("figure files for a pit with no figure", i=i, figs=[f.name for f in figs])


def compare_rows(p, tables, stage):
    """Each table's rows must be the rows sent, value for value: a number to
    within rounding, text exactly, and a blank as -9999."""
    for key, (section, cols) in COLUMNS.items():
        if key not in tables:
            continue
        header, data, fname = tables[key]
        sent = p.get(section) or []
        if not sent:
            if data and not all(set(r) <= {"-9999"} for r in data):
                find("rows in the CSV of an empty section", file=fname, rows=data[:2])
            continue
        if len(data) != len(sent):
            find("CSV row count differs from what was sent", file=fname, sent=len(sent), got=len(data), stage=stage)
            continue
        for label, field in cols:
            if label not in header:
                if any(not blank(r.get(field)) for r in sent):
                    find("measured column missing from a CSV", file=fname, col=label)
                continue
            got = [row[header.index(label)] for row in data]
            for k, (s, g) in enumerate(zip((r.get(field) for r in sent), got)):
                if blank(s):
                    if g != "-9999":
                        find("blank not written as -9999", file=fname, col=label, row=k, got=g[:40])
                        break
                elif isinstance(s, (int, float)):
                    if not numeq(s, g):
                        find("CSV number differs from what was sent", file=fname, col=label, row=k, sent=s, got=g)
                        break
                elif s.replace("\r\n", "\n").strip() != g.replace("\r\n", "\n").strip():
                    find("CSV text differs from what was sent", file=fname, col=label, row=k,
                         sent=s[:60], got=g[:60])
                    break


def same(a, b):
    if blank(a) and blank(b):
        return True
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-9
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return all(same(a.get(k), b.get(k)) for k in a)
    return a == b


def check_reopen(p, site_id):
    """Opening the pit again gives back what was sent."""
    st, r = req("GET", f"/api/load/{site_id}")
    if st != 200 or not r.get("ok"):
        find("reopen failed", status=st, msg=str(r)[:200])
        return
    got = r["pit"]
    for k, v in p["meta"].items():
        g = (got.get("meta") or {}).get(k)
        if not same(v, g):
            if isinstance(v, str) and isinstance(g, str) and v.strip() == g.strip():
                count("reopened with whitespace trimmed")
            else:
                find("reopened meta differs", key=k, sent=str(v)[:60], got=str(g)[:60])
    for sec in ("stratigraphy", "density", "temperature", "lwc", "ssa"):
        a, b = p.get(sec) or [], got.get(sec) or []
        if len(a) != len(b):
            find("reopened row count differs", section=sec, sent=len(a), got=len(b))
            continue
        for k, (ra, rb) in enumerate(zip(a, b)):
            for key, v in ra.items():
                g = rb.get(key)
                if same(v, g):
                    continue
                if isinstance(v, str) and isinstance(g, str) and v.strip() == g.strip():
                    count("reopened with whitespace trimmed")
                    continue
                find("reopened row differs", section=sec, row=k, key=key, sent=str(v)[:60], got=str(g)[:60])
                break
    for sec in ("weather", "ground", "ssa_calibration"):
        if not same(p.get(sec) or {}, got.get(sec) or {}):
            diff = {k: (v, (got.get(sec) or {}).get(k)) for k, v in p[sec].items()
                    if not same(v, (got.get(sec) or {}).get(k))}
            find(f"reopened {sec} differs", diff=str(diff)[:300])
    if not same(p["instruments"], got.get("instruments") or []):
        find("reopened instruments differ", sent=str(p["instruments"])[:200],
             got=str(got.get("instruments"))[:200])


def edit_and_archive_again(i, kind, p, site_id, revision_id, rng):
    q = json.loads(json.dumps(p))
    q["site_id"] = site_id
    q["base_revision_id"] = revision_id        # as the form names the revision it opened
    q["meta"]["comments"] = rng.choice(NOTES) + f" (edit {i})"
    strat = q["stratigraphy"]
    if len(strat) >= 2 and rng.random() < .5:        # merge the last two layers
        gone = strat.pop()
        strat[-1]["bottom"] = gone["bottom"]
    if q["density"] and rng.random() < .7:
        row = rng.choice(q["density"])
        key = next((k for k in ("a", "b", "c") if row.get(k) is not None), None)
        if key:
            row[key] = min(600, row[key] + 7)
    if rng.random() < .3:
        q["meta"]["density_resolution_method"] = (
            "interval_precedence" if q["meta"]["density_resolution_method"] == "depth_grid_averaging"
            else "depth_grid_averaging")
    t = time.perf_counter()
    st, r = req("POST", "/api/archive", q)
    timings["archive again"].append(time.perf_counter() - t)
    if st != 200 or not r.get("ok") or not r.get("updated"):
        find("archiving an edited pit failed", i=i, kind=kind, status=st, msg=str(r.get("msg") or r)[:200])
        return
    check_pit(i, kind, q, r, "archived again")
    check_reopen(q, site_id)
    folder = Path(r["folder"])
    n_csv = len(list((folder / "csv").glob("*")))
    n_fig = len(list((folder / "figures").glob("*"))) if (folder / "figures").exists() else 0
    if n_csv != 7 or n_fig > 2:
        find("files pile up when a pit is archived again", i=i, csv=n_csv, figures=n_fig)
    count("archived again")


def copy_to_send(site_id):
    """The CSVs in the pit's own file, in the file that Send a copy makes; or why not."""
    st, made = req("POST", "/api/send", {"site_ids": [site_id]})
    for step in ("pit/0", "done"):
        if st == 200:
            st, said = req("POST", f"/api/send/{made['id']}/{step}", {})
    if st != 200:
        return f"{st} {made if 'id' not in made else said}"[:200]
    st, body = req("GET", f"/api/send/{made['id']}", raw=True)
    if st != 200:
        return f"{st} {body[:200]!r}"
    with zipfile.ZipFile(io.BytesIO(body)) as whole:
        [own] = [n for n in whole.namelist() if n.endswith(".zip")]
        names = zipfile.ZipFile(io.BytesIO(whole.read(own))).namelist()
    req("POST", f"/api/send/{made['id']}/cancel", {})
    return sum(n.endswith(".csv") for n in names)


def one_pit(i):
    rng = random.Random(SEED * 100003 + i)
    kind, p = gen_pit(rng, i)
    t = time.perf_counter()
    st, r = req("POST", "/api/archive", p)
    seconds = time.perf_counter() - t
    timings["archive"].append(seconds)
    count("kind: " + kind)
    if seconds > SLOW_SECONDS:
        find("slow archive", i=i, kind=kind, seconds=round(seconds, 1),
             layers=len(p["stratigraphy"]), density_rows=len(p["density"]))
    if st != 200 or not r.get("ok"):
        find("a valid pit was refused or failed", i=i, kind=kind, status=st, msg=str(r.get("msg") or r)[:240])
        return None
    count("archived")
    try:
        check_pit(i, kind, p, r, "archived")
        check_reopen(p, r["site_id"])
        if rng.random() < .12:
            edit_and_archive_again(i, kind, p, r["site_id"], r.get("revision_id"), rng)
        if rng.random() < .08:
            t = time.perf_counter()
            st, body = req("POST", "/api/profile", p, raw=True)
            timings["preview"].append(time.perf_counter() - t)
            if any(p.get(s) for s in ("stratigraphy", "density", "temperature")) and \
                    (st != 200 or not body.startswith(b"\x89PNG")):
                find("preview failed", i=i, kind=kind, status=st, body=body[:200].decode("utf-8", "replace"))
            count("previewed")
        if rng.random() < .05:
            t = time.perf_counter()
            csvs = copy_to_send(r["site_id"])
            timings["copy to send"].append(time.perf_counter() - t)
            if csvs != 7:
                find("a copy to send without its seven CSVs", i=i, got=csvs)
            count("copied to send")
    except Exception:
        find("the checker itself failed", i=i, kind=kind, tb=traceback.format_exc()[-600:])
    return {"site_id": r["site_id"], "pit_id": p["meta"]["pit_id"], "site": p["meta"]["site"]}


# -- requests no form would send ----------------------------------------------

BAD_NUMBERS = ["abc", "", " ", "12", True, False, [], {}, [1], float("nan"), float("inf"), -float("inf"),
               10 ** 30, -10 ** 30, 2 ** 63, 2 ** 64, 1e308, -1e-320, "1e5", "0x10", "1,5"]
NOT_TEXT = [123, 1.5, True, [], {}, ["a"], {"a": 1}]
ODD_TEXTS = ["a\ud800b", "a\x00b", "x" * 300_000, "\u202eevil", "line\nbreak", "\x1b[31mred", "   ",
             "<script>alert(1)</script>"]
BAD_DATES = ["2026-02-30", "2026-2-1", "20260210", "", "0000-01-01", "9999-12-31", "2026-02-10T00:00",
             "tomorrow", None, 20260210]
BAD_TIMES = ["2400", "0960", "abc", "930", "09:30", "-100", 930]
ODD_IDS = ["../../escape", "a/b\\c", "..", ".", "CON", "x" * 1000, "  ", "ID with spaces", "ÜñïçødéID",
           "id\x00nul", "id\nnl", "%2e%2e%2f"]
# Characters no field can hold (repository._value_error, stated here again).
_UNHOLDABLE = re.compile(r"[\ud800-\udfff\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_COMMENT_BOXES = {("meta", "comments"), ("meta", "comment_misc")}
# Fixed-choice fields given a value the form does not offer.
OFF_THE_LIST = {
    "ground roughness 'Bumpy'": lambda p: p["ground"].__setitem__("roughness", "Bumpy"),
    "vegetation 'cactus'": lambda p: p["ground"].__setitem__("vegetation", ["cactus"]),
    "GPS unit 'km'": lambda p: p["meta"].__setitem__("gps_uncertainty_unit", "km"),
    "UTM hemisphere 'X'": lambda p: p["meta"].__setitem__("utm_hemisphere", "X"),
    "SSA instrument 'IceCube 3'": lambda p: p["ssa_calibration"].__setitem__("instrument", "IceCube 3"),
    "SWE sample 'D'": lambda p: p["ground"].__setitem__(
        "swe_samples", [{"sample": "D", "depth": 40, "swe": 120, "density": 300}]),
}


def numeric_slots(p):
    slots = [("meta", k) for k in ("total_depth", "utm_easting", "utm_northing", "utm_zone_number", "latitude",
                                   "longitude", "elevation", "slope_angle", "gps_uncertainty")]
    slots.append(("ground", "veg_height"))
    for sec, keys in (("stratigraphy", ("top", "bottom", "gmin", "gmax", "gavg", "layer_density_a",
                                        "layer_density_b", "layer_density")),
                      ("density", ("top", "bottom", "a", "b", "c")), ("temperature", ("height", "temp")),
                      ("lwc", ("top", "bottom", "a", "b")), ("ssa", ("height", "signal", "reflectance", "ssa"))):
        for k in range(len(p.get(sec) or [])):
            slots += [(sec, k, key) for key in keys]
    for k in range(len(p["ground"].get("swe_samples") or [])):
        slots += [("swe", k, key) for key in ("depth", "swe", "density")]
    return slots


def text_slots(p):
    slots = [("meta", k) for k in ("site", "location", "recorded_by", "surveyors", "comments", "figure_title",
                                   "gps_device", "lwc_device_sn", "density_cutter", "comment_misc")]
    for sec in ("stratigraphy", "ssa"):
        slots += [(sec, k, "comments") for k in range(len(p.get(sec) or []))]
    return slots


def put(p, slot, v):
    if slot[0] in ("meta", "ground"):
        p[slot[0]][slot[1]] = v
    elif slot[0] == "swe":
        p["ground"]["swe_samples"][slot[1]][slot[2]] = v
    else:
        p[slot[0]][slot[1]][slot[2]] = v


def break_one_thing(rng, p):
    """(what was broken, whether the server must refuse it, the payload).
    Where refusing is not certain (odd but possible input), either answer
    passes; a server error never does."""
    op = rng.choice(["bad_number", "not_text", "odd_text", "structure", "interval", "date", "time", "pit_id",
                     "vocabulary", "off_the_list", "checklist", "method", "site_id", "manifest", "big_table",
                     "missing_meta", "unsorted"])
    must_refuse = True
    if op == "bad_number":
        slot, v = rng.choice(numeric_slots(p)), rng.choice(BAD_NUMBERS)
        put(p, slot, v)
        desc = f"{slot} = {v!r}"[:120]
        is_number = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
        must_refuse = not is_number or abs(v) > NUMBER_LIMIT
    elif op == "not_text":
        slot, v = rng.choice(text_slots(p)), rng.choice(NOT_TEXT)
        put(p, slot, v)
        desc = f"{slot} = {v!r}"
    elif op == "odd_text":
        slot, v = rng.choice(text_slots(p)), rng.choice(ODD_TEXTS)
        put(p, slot, v)
        desc = f"{slot} = {v[:20]!r}…" if len(v) > 20 else f"{slot} = {v!r}"
        box = slot in _COMMENT_BOXES
        must_refuse = bool(_UNHOLDABLE.search(v)) or len(v) > (NOTE_MAX if box else TEXT_MAX) \
            or (not box and bool(re.search(r"[\r\n]", v)))
    elif op == "structure":
        where = rng.choice(["meta", "stratigraphy", "density", "temperature", "weather", "ground", "instruments",
                            "row", "payload"])
        v = rng.choice([None, {}, "x", 5, [1, 2], [None], [[]], True])
        if where == "payload":
            return f"payload = {v!r}", True, v
        if where == "row":
            sec = rng.choice(["stratigraphy", "density", "temperature"])
            had_rows = bool(p[sec])
            if had_rows:
                p[sec][0] = v
            desc = f"{sec}[0] = {v!r}"
            must_refuse = had_rows and not isinstance(v, dict)
        else:
            p[where] = v
            desc = f"{where} = {v!r}"
            must_refuse = (where == "meta" or v not in (None, {}) if where in ("meta", "weather", "ground")
                           else v is not None and v != [])
    elif op == "interval":
        sec = rng.choice([s for s in ("stratigraphy", "density", "lwc", "temperature") if p.get(s)] or ["stratigraphy"])
        if not p.get(sec):
            p["stratigraphy"] = [{"top": 10, "bottom": 5, "gtype": "RG"}]
        row = rng.choice(p[sec])
        hs = p["meta"]["total_depth"]
        if sec == "temperature":
            row["height"] = rng.choice([-11, hs + 11, -1000])
            desc = f"temperature height {row['height']}"
        else:
            how = rng.choice(["swap", "equal", "above", "below"])
            if how == "swap":
                row["top"], row["bottom"] = row["bottom"], row["top"] + (1 if row["top"] == row["bottom"] else 0)
            elif how == "equal":
                row["bottom"] = row["top"]
            elif how == "above":
                row["top"] = hs + 11
            else:
                row["bottom"] = -1
            desc = f"{sec} interval {how}"
    elif op == "date":
        v = rng.choice(BAD_DATES)
        p["meta"]["date"] = v
        desc = f"date = {v!r}"
        must_refuse = v != "9999-12-31"        # odd, but a real date
    elif op == "time":
        key = rng.choice(["pit_open_time", "temp_time_start", "temp_time_end"])
        v = rng.choice(BAD_TIMES)
        p["meta"][key] = v
        desc = f"{key} = {v!r}"
    elif op == "pit_id":
        v = rng.choice(ODD_IDS)
        p["meta"]["pit_id"] = v
        desc = f"pit_id = {v[:30]!r}"
        must_refuse = not v.strip() or len(v) > NAME_MAX or bool(_UNHOLDABLE.search(v)) or "\n" in v
    elif op == "vocabulary":
        what = rng.choice(["gtype", "hardness", "wetness", "weather", "ground"])
        if what in ("gtype", "hardness", "wetness"):
            if not p["stratigraphy"]:
                p["stratigraphy"] = [{"top": p["meta"]["total_depth"], "bottom": 0}]
            p["stratigraphy"][0][what] = rng.choice(["XX", "rg", "f", 5])
            desc = f"layer {what} = {p['stratigraphy'][0][what]!r}"
        elif what == "weather":
            v = rng.choice([["Sunny"], "Clear", [1], [["Clear"]], {"a": 1}])
            p["weather"]["sky"] = v
            desc = f"weather sky = {v!r}"
        else:
            v = rng.choice([["Muddy"], "Frozen", [None]])
            p["ground"]["condition"] = v
            desc = f"ground condition = {v!r}"
    elif op == "off_the_list":
        desc = rng.choice(sorted(OFF_THE_LIST))
        OFF_THE_LIST[desc](p)
    elif op == "checklist":
        if rng.random() < .5:
            row = next(r for r in p["instruments"] if r["name"] in _TASK_CHECKLIST_NAMES)
            row.update(used="Y", sn="CAM-1")
            desc = f"a serial number on {row['name']!r}"
        else:
            if not p["ssa"]:
                p["ssa"] = [{"height": 1, "signal": None, "reflectance": None, "ssa": 20,
                             "grain_type": "", "comments": ""}]
            next(r for r in p["instruments"] if r["name"] == SSA_CHECKLIST_ROW)["used"] = "N"
            desc = f"SSA readings with {SSA_CHECKLIST_ROW} not used"
    elif op == "method":
        v = rng.choice([None, "", "interval_averaging", 5, "INTERVAL_PRECEDENCE"])
        p["meta"]["density_resolution_method"] = v
        desc = f"method = {v!r}"
    elif op == "site_id":
        v = rng.choice(["does-not-exist", 123, "", "../x", "0" * 64])
        p["site_id"] = v
        desc = f"site_id = {v!r}"
        must_refuse = v != ""                  # "" is a new pit
    elif op == "manifest":
        v = rng.choice([None, {}, "x", [1], [{"queue_id": 5}], [{"bogus": True}]])
        p["attachment_manifest"] = v
        desc = f"photo manifest = {v!r}"
    elif op == "big_table":
        hs = p["meta"]["total_depth"]
        n = rng.choice([500, 2000])
        p["density"] = [{"top": hs, "bottom": max(0, hs - 1), "a": 200 + k % 300, "b": None, "c": None}
                        for k in range(n)]
        desc = f"{n} density rows on one interval"
        must_refuse = False
    elif op == "missing_meta":
        key = rng.choice(["location", "site", "pit_id", "recorded_by", "surveyors", "date"])
        p["meta"].pop(key, None)
        desc = f"meta without {key}"
    else:
        for sec in ("stratigraphy", "density", "temperature"):
            rng.shuffle(p[sec])
        desc = "rows in random order"
        must_refuse = False
    return desc, must_refuse, p


def one_broken_request(k):
    rng = random.Random(SEED * 7919 + k)
    _, p = gen_pit(rng, 50000 + k)
    desc, must_refuse, body = break_one_thing(rng, p)
    meta = body.get("meta") if isinstance(body, dict) else None
    if isinstance(meta, dict) and isinstance(meta.get("pit_id"), str) and meta["pit_id"].strip():
        meta["pit_id"] = meta["pit_id"][:900] + f"F{k}"      # unique, so no "already exists"
    for route in ("/api/archive",) + (("/api/profile",) if rng.random() < .35 else ()):
        t = time.perf_counter()
        st, out = req("POST", route, body, raw=True)
        seconds = time.perf_counter() - t
        timings["broken " + route].append(seconds)
        count(f"broken {route} {st}")
        if seconds > SLOW_SECONDS:
            find("slow answer to a broken request", route=route, case=desc, seconds=round(seconds, 1))
        if st >= 500:
            find(f"{st} from {route}", case=desc, body=out[:240].decode("utf-8", "replace"))
        elif route != "/api/archive":
            continue
        elif st == 200:
            if must_refuse:
                find("a broken pit was archived", case=desc)
            folder = json.loads(out).get("folder") or ""
            if not inside_exports(folder):
                find("export folder outside the exports folder", case=desc, folder=folder)
        elif st == 400:
            try:
                msg = json.loads(out).get("msg")
            except ValueError:
                msg = None
            if not msg:
                find("refused without a message", case=desc, body=out[:200].decode("utf-8", "replace"))


# -- the run ------------------------------------------------------------------

def check_home(pits):
    seen, offset = [], 0
    while True:
        st, r = req("GET", f"/api/pits?offset={offset}")
        if st != 200:
            find("paging through Home failed", offset=offset, status=st)
            break
        seen += r["pits"]
        if not r.get("has_more"):
            break
        offset += len(r["pits"])
    ids = [x["site_id"] for x in seen]
    count("listed on Home", len(ids))
    if len(ids) != len(set(ids)):
        find("Home lists a pit twice", ids=[k for k, v in Counter(ids).items() if v > 1][:5])
    if {x["site_id"] for x in pits} - set(ids):
        find("archived pits missing from Home", n=len({x["site_id"] for x in pits} - set(ids)))
    dates = [x.get("date") for x in seen]
    if all(dates) and any(a < b for a, b in zip(dates, dates[1:])):
        k = next(j for j, (a, b) in enumerate(zip(dates, dates[1:])) if a < b)
        find("Home is not newest first", at=k, around=dates[max(0, k - 1):k + 3])
    rng = random.Random(SEED)
    for x in rng.sample(pits, min(40, len(pits))):
        for q in (x["pit_id"], x["site"]):
            st, r = req("GET", "/api/pits?q=" + urllib.parse.quote(q))
            if st != 200:
                find("search failed", q=q, status=st)
            elif x["site_id"] not in {y["site_id"] for y in r["pits"]} and r.get("total", 0) <= 50:
                find("search misses a pit", q=q)
    for q in ("%", "_", "%%", "'", '"', "\\", "' OR 1=1 --", "❄️", "a" * 500, "\x00"):
        st, _ = req("GET", "/api/pits?q=" + urllib.parse.quote(q))
        if st != 200:
            find("an odd search was not answered", q=q, status=st)
    st, _ = req("GET", "/api/workspace")
    if st != 200:
        find("Home's summary failed", status=st)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(root):
    """CryoPit on a free port with a new data folder, with no rate limit in
    the way: the stress is the point."""
    port = free_port()
    env = {**os.environ, "CRYOPIT_DATA_DIR": str(root / "data"), "CRYOPIT_HOST": "127.0.0.1",
           "CRYOPIT_PORT": str(port), "CRYOPIT_ENABLE_EDIT": "true", "CRYOPIT_TRUST_PROXY_AUTH": "false",
           "CRYOPIT_DEV_USER": "stress",
           **{f"CRYOPIT_RATE_LIMIT_{kind}_PER_MINUTE": "10000"
              for kind in ("WRITES", "UPLOADS", "EXPORTS", "PREVIEWS")}}
    with open(root / "server.log", "wb") as log:
        server = subprocess.Popen([sys.executable, "-m", "cryopit"], cwd=ROOT, env=env,
                                  stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        if server.poll() is not None:
            raise SystemExit("CryoPit did not start:\n" + server_log(root)[-2000:])
        try:
            with _direct.open(base + "/healthz", timeout=1):
                return server, base
        except OSError:
            time.sleep(0.5)
    server.kill()
    raise SystemExit("CryoPit did not answer within a minute.")


def stop_server(server):
    server.terminate()
    try:
        server.wait(timeout=20)
    except subprocess.TimeoutExpired:
        server.kill()
        server.wait()


def server_log(root):
    return (root / "server.log").read_bytes().replace(b"\0", b"").decode("utf-8", "replace")


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))]


def main():
    global BASE, EXPORTS, SEED
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--pits", type=int, default=300, help="valid pits to archive (300)")
    parser.add_argument("--fuzz", type=int, default=800, help="broken requests to send (800)")
    parser.add_argument("--seed", type=int, default=1, help="the same seed makes the same pits and requests (1)")
    parser.add_argument("--report", type=Path, help="also write the counts, findings and timings here, as JSON")
    parser.add_argument("--keep", action="store_true", help="keep the data folder even when nothing is found")
    args = parser.parse_args()
    SEED = args.seed
    sys.stdout.reconfigure(errors="backslashreplace")     # a console that cannot print every name

    root = Path(tempfile.mkdtemp(prefix="cryopit-stress-"))
    EXPORTS = root / "data" / "exports"
    print(f"CryoPit stress test · seed {SEED} · {args.pits} pits · {args.fuzz} broken requests")
    print(f"  data     : {root / 'data'}", flush=True)
    server, BASE = start_server(root)
    try:
        started = time.perf_counter()
        with ThreadPoolExecutor(8) as pool:
            pits = [x for x in pool.map(one_pit, range(args.pits)) if x]
        archive = timings["archive"] or [0]
        print(f"  pits     : {counts['archived']} of {args.pits} archived in {time.perf_counter() - started:.0f} s; "
              f"{counts['archived again']} archived again, {counts['previewed']} previewed, "
              f"{counts['copied to send']} copied to send")
        print(f"  archive  : {pct(archive, .5):.1f} s typical, {pct(archive, .95):.1f} s p95, "
              f"{max(archive):.1f} s slowest")
        check_home(pits)
        print(f"  Home     : {counts['listed on Home']} pits listed", flush=True)
        started = time.perf_counter()
        with ThreadPoolExecutor(6) as pool:
            list(pool.map(one_broken_request, range(args.fuzz)))
        refused = sum(v for k, v in counts.items() if k.startswith("broken /api/archive 4"))
        slowest = max([s for k, v in timings.items() if k.startswith("broken") for s in v] or [0])
        print(f"  broken   : {args.fuzz} sent in {time.perf_counter() - started:.0f} s; {refused} refused, "
              f"{counts['broken /api/archive 200']} saved as merely odd; slowest answer {slowest:.1f} s")
        st, _ = req("GET", "/healthz")
        if st != 200:
            find("not healthy after the broken requests", status=st)
        # an odd Pit ID such as ../../escape must not reach past exports/
        beside = set(os.listdir(root)) - {"data", "server.log"}
        if beside:
            find("files appeared beside the data folder", names=sorted(beside)[:10])
    except KeyboardInterrupt:
        stop_server(server)
        raise SystemExit(f"\nStopped. The data folder is kept: {root}")
    finally:
        if server.poll() is None:
            stop_server(server)
    # An error is logged as "[time] ERROR in name: message", often with its
    # traceback below; a traceback alone comes from outside the logger.
    lines = server_log(root).splitlines()
    logged = [bool(re.search(r"\] (ERROR|CRITICAL) in ", line)) for line in lines]
    errors = [line for k, line in enumerate(lines)
              if logged[k] or (line.startswith("Traceback") and not (k and logged[k - 1]))]
    for line in errors:
        find("the server logged an error", line=line[:300])
    print(f"  log      : {len(errors)} error line{'s' * (len(errors) != 1)}")
    if args.report:
        args.report.write_text(json.dumps({
            "seed": SEED, "pits": args.pits, "broken_requests": args.fuzz,
            "counts": dict(sorted(counts.items())),
            "findings": {k: {"times": found[k], "examples": v} for k, v in findings.items()},
            "timing": {k: {"n": len(v), "p50": round(pct(v, .5), 2), "p95": round(pct(v, .95), 2),
                           "max": round(max(v), 2)} for k, v in sorted(timings.items()) if v},
        }, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        print(f"  report   : {args.report}")
    if findings:
        print(f"\n{sum(found.values())} findings of {len(findings)} kinds:")
        for kind, examples in findings.items():
            print(f"  {kind} (×{found[kind]})")
            for example in examples[:3]:
                print("    " + json.dumps(example, ensure_ascii=False, default=str)[:300])
        print(f"\nThe data folder is kept: {root}")
        raise SystemExit(1)
    if args.keep:
        print(f"\nNo findings. The data folder is kept: {root}")
    else:
        shutil.rmtree(root, ignore_errors=True)
        print("\nNo findings.")


if __name__ == "__main__":
    main()
