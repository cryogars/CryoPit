"""Persistence for immutable pit identities.

``site_id`` is the internal, immutable identity. ``pit_id`` remains the
human-facing identifier and may be corrected while editing a loaded record.
Re-archives update the site row in place and rebuild only form-derived child
rows; attachment rows are never deleted or reconstructed.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import statistics
import unicodedata
import uuid
from datetime import date as _date

from .text_limits import NAME_MAX, NOTE_MAX, TEXT_MAX
from .attachment_limits import (ATTACH_CATEGORIES, ATTACH_MAX_BYTES, ATTACH_PIT_LIMITS,
                                ATTACH_TOTAL, STRAT_PER_LAYER)
from .auth import current_user, unforeseen
from .config import ATTACHMENT_MAX_MB, DATA_DIR, EXPORT_DIR, campaign_for
from .db import get_conn
from .fileutil import disk_problem
from .density import DENSITY_METHODS, METHOD_REQUIRED, DensityValidationError, analyze
from . import grains
from .layer_photos import moves_for, refile
from .revisions import record_hash, record_revision

GROUND_PROBE_MIN_CM = -10.0
# Any height may sit up to 10 cm ABOVE the recorded total depth: a temperature
# reading, the top of a density or LWC interval or of a layer, an SSA reading.
# HS is measured at one spot and the surface along a pit wall is rarely flat
# (drifts, sastrugi, slope). The form warns; beyond this it is a typo. Below
# the ground only temperature has room, for soil readings (GROUND_PROBE_MIN_CM).
ABOVE_SURFACE_CM = 10.0
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

_TASK_CHECKLIST_NAMES = {
    "HS Transects", "Snow Scope Transects",
    "Stratigraphy pictures", "Pit pictures",
}

# §6's one-choice LWC sensor. Whichever it is, §9's "Digital LWC" row (the
# sheet's name for it) says one was used, as each of §8's SSA devices is its
# "SSA / NIR Box". lwc.py has each sensor's formula for the LWC file.
LWC_INSTRUMENTS = ("SLF SnowPro-40", "SLF SnowPro-30", "SLF SnowPro-17", "A2 Photonic WISe")
LWC_CHECKLIST_ROW = "Digital LWC"

_GROUND_CONDITION_CHOICES = {"Frozen", "Moist", "Saturated"}

# Fields the form fills from a fixed list: a pick-one group, a select, or
# collect() itself. A value from outside the list would be saved and exported
# but not shown when the pit is opened again, so it is refused.
# test_server_validation checks every list against the templates and the JS.
_GROUND_CHOICES = {
    "roughness": ("Smooth (<5 cm)", "Rough (5-20 cm)", "Rugged (>20 cm)"),
    "canopy": ("No trees", "Sparse (5-20%)", "Open (20-70%)", "Closed (>70%)"),
    "snow_cover": ("Continuous", "Discontinuous", "Patchy"),
    "standing_water": ("Yes", "No"),
    "melt_evidence": ("Y", "N"),
}
VEGETATION = ("bare", "grass", "shrub", "deadfall")
SWE_SAMPLES = ("A", "B", "C")
_META_CHOICES = {
    "utm_hemisphere": ("N", "S"),
    "coord_source": ("utm", "latlon"),
    "gps_uncertainty_unit": ("m", "cm", "ft"),
}
SSA_INSTRUMENTS = ("IceCube", "IRIS2", "IRIS")
# §8's instruments are all this one row of §9's checklist.
SSA_CHECKLIST_ROW = "SSA / NIR Box"

_WEATHER_CHOICES = {
    "precip_rate": {
        "None", "Very light (0.5 cm/hr)", "Light (1 cm/hr)",
        "Moderate (5 cm/hr)", "Heavy (10 cm/hr)",
    },
    "precip_type": {"None", "Rain", "Snow", "Graupel", "Hail", "Rain/Snow mix"},
    "sky": {"Clear", "Few (<1/4)", "Scattered (1/4-1/2)", "Broken (>1/2)", "Overcast"},
    "wind": {"Calm (0 mph)", "Light (1-16 mph)", "Moderate (17-25 mph)",
             "Strong (26-38 mph)", "Extreme (>38 mph)"},
}


def _weather_values(value, label="Weather"):
    """One weather or ground choice's selections, each once; none when absent."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list.")
    out = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{label} must contain non-empty text values.")
        item = item.strip()
        if item not in out:
            out.append(item)
    return out


def _weather_text(value):
    return "; ".join(_weather_values(value)) or None


def _normalize_weather(payload):
    raw = payload.get("weather")
    if raw is None:
        raw = {}
        payload["weather"] = raw
    if not isinstance(raw, dict):
        raise ValueError("weather must be an object")
    for key, choices in _WEATHER_CHOICES.items():
        label = f"Weather {key.replace('_', ' ')}"
        values = _weather_values(raw.get(key), label)
        invalid = [value for value in values if value not in choices]
        if invalid:
            raise ValueError(f"{label} has an invalid value.")
        if "None" in values and len(values) > 1:
            raise ValueError(f"{label} cannot combine None with another value.")
        raw[key] = values



def _normalize_ground(payload):
    raw = payload.get("ground")
    if raw is None:
        raw = {}
        payload["ground"] = raw
    if not isinstance(raw, dict):
        raise ValueError("ground must be an object")
    values = _weather_values(raw.get("condition"), "Ground condition")
    invalid = [value for value in values if value not in _GROUND_CONDITION_CHOICES]
    if invalid:
        raise ValueError("Ground condition has an invalid value.")
    raw["condition"] = values
    values = _weather_values(raw.get("vegetation"), "Vegetation")
    if any(value not in VEGETATION for value in values):
        raise ValueError("Vegetation has an invalid value.")
    raw["vegetation"] = values


def _instrument_used(value):
    if value in ("Y", "N"):
        return value
    if value is None or value == "":
        return None
    raise ValueError(f"invalid instrument used state: {value!r}")


def normalize_queue_id(value):
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError(f"invalid photo queue_id: {value!r}") from exc


def _photo_name(text):
    """A photograph's own name in one plain line. It is only shown, so an odd
    one is no reason to refuse the photograph, or the pit."""
    for odd in (_SURROGATE_RE, _CONTROL_RE, _LINE_BREAK_RE):
        text = odd.sub(" ", text)
    return text.strip()[:255].strip() or "photo"


def _attachment_manifest(payload):
    """Validate and normalize the browser's durable photo-outbox manifest.

    The manifest contains metadata only; image bytes are uploaded separately.
    It is deliberately excluded from raw_json because it is workflow state, not
    a scientific form field. Archive always sends one: the photographs queued
    with the pit, or an empty list.
    """
    raw = payload.get("attachment_manifest")
    if not isinstance(raw, list):
        raise ValueError("attachment_manifest must be a list (empty when no photographs are queued).")
    if len(raw) > ATTACH_TOTAL:
        raise ValueError(f"attachment_manifest exceeds the {ATTACH_TOTAL}-file pit limit")
    out, seen = [], set()
    for i, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise ValueError(f"Photo manifest row {i} must be an object.")
        qid = normalize_queue_id(item.get("queue_id"))
        if qid in seen:
            raise ValueError(f"Photo manifest repeats queue_id {qid}.")
        seen.add(qid)
        category = item.get("category")
        category = category.strip() if isinstance(category, str) else None
        if category not in ATTACH_CATEGORIES:
            raise ValueError(f"Photo manifest row {i} has an invalid category.")
        filename = item.get("filename")
        if not isinstance(filename, str):
            raise ValueError(f"Photo manifest row {i} needs a valid filename.")
        filename = _photo_name(filename)
        mime = item.get("mime_type")
        mime = mime[:127] if isinstance(mime, str) and _one_plain_line(mime) else None
        size = item.get("size_bytes")
        if size is not None:
            if isinstance(size, bool) or not isinstance(size, int) or size < 0:
                raise ValueError(f"Photo manifest row {i} has an invalid size.")
            if size > ATTACH_MAX_BYTES:
                raise ValueError(f"Photo manifest row {i} exceeds the {ATTACHMENT_MAX_MB} MB limit.")
        digest = item.get("sha256") or None
        if digest and not (isinstance(digest, str) and _SHA256_RE.fullmatch(digest := digest.lower())):
            raise ValueError(f"Photo manifest row {i} has an invalid SHA-256.")
        top, bottom = item.get("top_cm"), item.get("bottom_cm")
        for value, label in ((top, "top_cm"), (bottom, "bottom_cm")):
            if value is not None and not (_is_number(value) and abs(value) <= NUMBER_LIMIT):
                raise ValueError(f"Photo manifest row {i} has an invalid {label}.")
        if category == "stratigraphy":
            if top is None or bottom is None or top <= bottom:
                raise ValueError(f"Photo manifest row {i} needs a valid layer interval.")
        else:
            top = bottom = None
        out.append({
            "queue_id": qid, "category": category, "filename": filename,
            "mime_type": mime or None,
            "size_bytes": size, "client_sha256": digest,
            "top_cm": top, "bottom_cm": bottom,
        })
    return out


def _is_manifest_pdf(item):
    return item.get("mime_type") == "application/pdf" or item["filename"].lower().endswith(".pdf")


def _assert_room_in_layer(conn, site_id, item):
    stored = conn.execute(
        """SELECT COUNT(*) FROM attachments WHERE site_id=? AND category='stratigraphy'
             AND top_cm IS ? AND bottom_cm IS ?""",
        (site_id, item["top_cm"], item["bottom_cm"])).fetchone()[0]
    pending = conn.execute(
        """SELECT COUNT(*) FROM attachment_uploads
           WHERE site_id=? AND status='pending' AND category='stratigraphy'
             AND top_cm IS ? AND bottom_cm IS ?""",
        (site_id, item["top_cm"], item["bottom_cm"])).fetchone()[0]
    if stored + pending >= STRAT_PER_LAYER:
        raise ValueError(f"Expected photographs exceed the {STRAT_PER_LAYER}-photo limit for this layer.")


def _assert_manifest_capacity(conn, site_id, item):
    stored_total = conn.execute(
        "SELECT COUNT(*) FROM attachments WHERE site_id=?", (site_id,)).fetchone()[0]
    pending_total = conn.execute(
        "SELECT COUNT(*) FROM attachment_uploads WHERE site_id=? AND status='pending'",
        (site_id,)).fetchone()[0]
    if stored_total + pending_total >= ATTACH_TOTAL:
        raise ValueError(f"Expected photographs exceed the {ATTACH_TOTAL}-file pit limit.")

    category = item["category"]
    if category == "stratigraphy":
        _assert_room_in_layer(conn, site_id, item)
        return

    stored = conn.execute(
        "SELECT COUNT(*) FROM attachments WHERE site_id=? AND category=?",
        (site_id, category)).fetchone()[0]
    pending = conn.execute(
        "SELECT COUNT(*) FROM attachment_uploads WHERE site_id=? AND category=? AND status='pending'",
        (site_id, category)).fetchone()[0]
    if stored + pending >= ATTACH_PIT_LIMITS[category]:
        raise ValueError(f"Expected photographs exceed the {ATTACH_PIT_LIMITS[category]}-file {category} limit.")

    if category == "sheet":
        stored_pdf = conn.execute(
            "SELECT 1 FROM attachments WHERE site_id=? AND category='sheet' AND filename LIKE '%.pdf' LIMIT 1",
            (site_id,)).fetchone()
        pending_rows = conn.execute(
            """SELECT original_filename,mime_type FROM attachment_uploads
               WHERE site_id=? AND category='sheet' AND status='pending'""",
            (site_id,)).fetchall()
        pending_pdf = any((mime == "application/pdf" or name.lower().endswith(".pdf"))
                          for name, mime in pending_rows)
        if (_is_manifest_pdf(item) and (stored + pending > 0)) or \
                (not _is_manifest_pdf(item) and (stored_pdf or pending_pdf)):
            raise ValueError("The pit sheet is one PDF or up to three images, never a mix.")


def _sync_attachment_manifest(conn, site_id, manifest):
    """Upsert expected uploads without deleting expectations from elsewhere.

    Absence from one browser's manifest is not cancellation: another device may
    hold that queued photo.  Cancellation is an explicit API operation.
    """
    for item in manifest:
        existing = conn.execute(
            """SELECT site_id,status,category,top_cm,bottom_cm,original_filename,
                      size_bytes,client_sha256
               FROM attachment_uploads WHERE queue_id=?""",
            (item["queue_id"],)).fetchone()
        if existing and existing[0] != site_id:
            raise ValueError(f"Photo queue_id {item['queue_id']} already belongs to another pit.")
        if existing and existing[1] == "cancelled":
            raise ValueError(f"Photo queue_id {item['queue_id']} was cancelled and cannot be reused.")
        if existing and existing[2] != item["category"]:
            raise ValueError(f"Photo queue_id {item['queue_id']} changed category.")
        if existing and existing[5] != item["filename"]:
            raise ValueError(f"Photo queue_id {item['queue_id']} changed filename.")
        if existing and existing[6] is not None and item["size_bytes"] is not None \
                and existing[6] != item["size_bytes"]:
            raise ValueError(f"Photo queue_id {item['queue_id']} changed file size.")
        if existing and existing[7] and item["client_sha256"] \
                and existing[7] != item["client_sha256"]:
            raise ValueError(f"Photo queue_id {item['queue_id']} changed checksum.")
        if existing:
            # A retry may fill metadata the browser could not give the first time,
            # but never changes the identity or reverts stored to pending. One
            # that is still to arrive goes with its layer (layer_photos.py).
            if existing[1] == "pending" and existing[3:5] != (item["top_cm"], item["bottom_cm"]):
                _assert_room_in_layer(conn, site_id, item)
                conn.execute("UPDATE attachment_uploads SET top_cm=?,bottom_cm=? WHERE queue_id=?",
                             (item["top_cm"], item["bottom_cm"], item["queue_id"]))
            conn.execute(
                """UPDATE attachment_uploads SET original_filename=?, mime_type=?,
                   size_bytes=COALESCE(?,size_bytes),
                   client_sha256=COALESCE(?,client_sha256), updated_at=datetime('now')
                   WHERE queue_id=?""",
                (item["filename"], item["mime_type"], item["size_bytes"],
                 item["client_sha256"], item["queue_id"]))
        else:
            _assert_manifest_capacity(conn, site_id, item)
            conn.execute(
                """INSERT INTO attachment_uploads
                   (queue_id,site_id,category,original_filename,mime_type,size_bytes,
                    client_sha256,top_cm,bottom_cm,status)
                   VALUES (?,?,?,?,?,?,?,?,?,'pending')""",
                (item["queue_id"], site_id, item["category"], item["filename"],
                 item["mime_type"], item["size_bytes"], item["client_sha256"],
                 item["top_cm"], item["bottom_cm"]))


# ---------------------------------------------------------------------------
# Server-side payload rules.
#
# The browser's validate() blocks bad input before Archive, but that only
# protects requests that come from the form. Anything else that reaches
# /api/archive (or a transfer import) must meet the same rules, so the server
# checks field TYPES first: a number sent as text ("5000") used to skip every
# range check below while the density engine still parsed it, which archived
# a 5000 kg/m3 density. Field lists mirror collect() in static/js/50_form_io.js.
# ---------------------------------------------------------------------------
_META_NUMBERS = ("total_depth", "utm_easting", "utm_northing", "utm_zone_number",
                 "latitude", "longitude", "elevation", "slope_angle", "gps_uncertainty")
_META_TEXT = ("pit_id", "location", "site", "campaign", "date", "recorded_by", "surveyors",
              "pit_open_time", "temp_time_start", "temp_time_end", "gps_device",
              "gps_uncertainty_unit", "lwc_instrument", "lwc_device_sn", "density_cutter",
              "density_resolution_method", "comments", "comment_weather",
              "comment_hardness", "comment_misc", "figure_title", "utm_hemisphere",
              "coord_source")
_META_FLAGS = ("no_instruments", "no_tasks")
# section -> (row label used in messages, numeric fields, text fields)
_ROW_FIELDS = {
    "temperature": ("Temperature row", ("height", "temp"), ()),
    "density": ("Density interval", ("top", "bottom", "a", "b", "c"), ()),
    "lwc": ("LWC interval", ("top", "bottom", "a", "b"), ()),
    "stratigraphy": ("Layer", ("top", "bottom", "gmin", "gmax", "gavg", "layer_density",
                               "layer_density_a", "layer_density_b"),
                     ("gtype", "hardness", "wetness", "comments")),
    "ssa": ("SSA row", ("height", "signal", "reflectance", "ssa"), ("grain_type", "comments")),
    "instruments": ("Instrument row", (), ("name", "sn")),
}
_GROUND_TEXT = ("roughness", "canopy", "snow_cover", "standing_water", "melt_evidence")
_SSA_CAL_TEXT = ("instrument", "operator", "measured_at", "notes")
# (meta key, label) in the browser's order and wording.
_REQUIRED_META = (("location", "Location"), ("site", "Site"), ("pit_id", "Pit ID"),
                  ("recorded_by", "Recorded by"), ("surveyors", "Field observers"),
                  ("date", "Date"))
# §1 site-measurement limits. Mirrors siteChecks() in
# static/js/80_layer_density.js, wording included. The deepest seasonal
# snowpack on record is about 11.8 m, so 1200 cm cannot be a real pit; the
# 500 cm warning (a likely mm/cm slip) lives in the form only, since warnings
# never block.
HS_MAX_CM = 1200
# Outside these, a reading is not snow: colder than any plausible snow
# temperature, or warmer (a dropped minus sign, °F, or a typo). The limits
# themselves only warn. Mirrors TEMP_MIN_C and TEMP_MAX_C in the form.
TEMP_MIN_C = -40
TEMP_MAX_C = 10
_SITE_RANGES = (("slope_angle", "Slope", 0, 90, "°"),
                ("latitude", "Latitude", -90, 90, "°"),
                ("longitude", "Longitude", -180, 180, "°"),
                ("elevation", "Elevation", -430, 8850, " m"))

# Dropdown vocabularies. Mirrors GRAINS, H and W in static/js/00_core.js; the form
# can only send these, and tests/test_server_validation.py fails if the lists
# drift apart. A blank value means "not recorded" and is allowed.
GRAIN_TYPES = grains.GRAIN_TYPES   # the ICSSG classes and subclasses, in order
HAND_HARDNESS = ("F", "4F", "1F", "P", "K", "I")
WETNESS = ("D", "M", "W", "V", "S")
# (section, row label, field, label in message, allowed values)
_DROPDOWNS = (("stratigraphy", "Layer", "gtype", "grain type", GRAIN_TYPES),
              ("stratigraphy", "Layer", "hardness", "hand hardness", HAND_HARDNESS),
              ("stratigraphy", "Layer", "wetness", "wetness", WETNESS),
              ("ssa", "SSA row", "grain_type", "grain type", GRAIN_TYPES))

# 0 to 9 only: \d also takes the digits of other alphabets.
_ISO_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_HHMM_RE = re.compile(r"^[0-9]{4}$")


def _is_number(v):
    """A real, finite JSON number. bool is excluded although it subclasses int."""
    return isinstance(v, int) and not isinstance(v, bool) or isinstance(v, float) and math.isfinite(v)


def _field_label(key):
    return key.replace("_", " ").capitalize()


# What no field of the form can hold, wherever it appears in a payload:
# - half of a surrogate pair: not text at all; it cannot be written as UTF-8
#   (the CSVs, raw_json), so it used to fail the archive.
# - control characters other than tab and line breaks: invisible on screen,
#   and a NUL breaks most CSV readers. collect() leaves them out of pasted
#   text, so only another client sends them.
# - a line break outside the comment boxes, the form's only multi-line
#   fields: the browser strips line breaks from every other field, so the
#   value would come back changed when the pit is opened.
# - a number beyond NUMBER_LIMIT. No reading comes near it, and an integer
#   past 2**63 cannot be stored at all ("The pit could not be saved").
# - text longer than its field (text_limits.py): the form's fields stop
#   typing there, and the Pit ID has its own ✖ in §1.
_SURROGATE_RE = re.compile(r"[\ud800-\udfff]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_LINE_BREAK_RE = re.compile(r"[\r\n]")
_MULTILINE = {("meta", key) for key in
              ("comments", "comment_weather", "comment_hardness", "comment_misc")}
# - lists in lists without end: they stop the JSON reader and writer.
NUMBER_LIMIT = 1e9
NESTED = 20         # a pit from the form is 4 deep
_NAMES = {("meta", "pit_id"), ("meta", "campaign")}


def _one_plain_line(text):
    """Text a one-line field could hold: valid Unicode, no control character."""
    return not (_SURROGATE_RE.search(text) or _CONTROL_RE.search(text)
                or _LINE_BREAK_RE.search(text))


def _path_label(path):
    """A payload position in the words of the other messages."""
    if len(path) == 2 and path[0] == "meta":
        return dict(_REQUIRED_META).get(path[1]) or _field_label(path[1])
    if len(path) == 3 and path[0] in _ROW_FIELDS and isinstance(path[1], int):
        return f"{_ROW_FIELDS[path[0]][0]} {path[1] + 1}: {path[2]}"
    words = " ".join(str(p + 1) if isinstance(p, int) else str(p) for p in path)
    return words.replace("_", " ").capitalize()


def _value_error(payload):
    """The first value no field of the form could hold (see above), else None.

    Every key and value is checked, fields this version does not know
    included, since raw_json keeps the payload whole. The photo manifest is
    workflow state, not part of the pit, and _attachment_manifest() checks it.
    """
    stack = [((), {k: v for k, v in payload.items() if k != "attachment_manifest"})]
    while stack:
        path, value = stack.pop()
        if len(path) > NESTED:
            return f"{_path_label(path[:1])} is not something the form sends."
        if isinstance(value, dict):
            if not all(_one_plain_line(key) for key in value):
                return "A field name contains characters no field can hold."
            stack.extend(((*path, k), v) for k, v in reversed(value.items()))
        elif isinstance(value, list):
            stack.extend(((*path, i), v) for i, v in reversed(list(enumerate(value))))
        elif isinstance(value, str):
            if _SURROGATE_RE.search(value):
                return f"{_path_label(path)} contains text that is not valid Unicode."
            if _CONTROL_RE.search(value):
                return f"{_path_label(path)} contains a control character."
            if path not in _MULTILINE and _LINE_BREAK_RE.search(value):
                return f"{_path_label(path)} must be one line."
            limit = NAME_MAX if path in _NAMES else NOTE_MAX if path in _MULTILINE else TEXT_MAX
            if len(value) > limit:
                return f"{_path_label(path)} is longer than {limit:,} characters."
        elif _is_number(value) and abs(value) > NUMBER_LIMIT:
            return f"{_path_label(path)} ({_num_text(value)}) is out of range."
    return None


# Keys of a payload that say how to archive it, not what was observed: they
# stay out of raw_json, the revision's hash and the archive marker's digest.
NOT_RECORD = frozenset({"overwrite", "site_id", "new_site_id", "base_revision_id",
                        "attachment_manifest", "photo_moves"})


def payload_shape_error(payload):
    """Return a message when a field has the wrong JSON type, or holds a
    value no field of the form can (_value_error), else None.

    Every numeric field must be a finite number or null and every text field a
    string or null, so the range rules in _validate_payload see real values.
    """
    def number(v):
        return v is None or _is_number(v)

    def text(v):
        return v is None or isinstance(v, str)

    # Self-contained so /api/profile can use it without the full validator.
    if not isinstance(payload, dict):
        return "Pit payload must be an object."
    if not text(payload.get("site_id")):
        return "site_id must be text."
    if not text(payload.get("base_revision_id")):
        return "base_revision_id must be text."
    for key in ("weather", "ground"):
        if payload.get(key) is not None and not isinstance(payload[key], dict):
            return f"{key} must be an object"
    m = payload.get("meta")
    if not isinstance(m, dict):
        return "meta must be an object"
    for key in _META_NUMBERS:
        if not number(m.get(key)):
            return f"{_field_label(key)} must be a number."
    for key in _META_TEXT:
        if not text(m.get(key)):
            return f"{_field_label(key)} must be text."
    for key in _META_FLAGS:
        if not isinstance(m.get(key, False), bool):
            return f"{_field_label(key)} must be true or false."

    for section, (label, numbers, texts) in _ROW_FIELDS.items():
        rows = payload.get(section)
        if rows is None:
            continue
        if not isinstance(rows, list):
            return f"{section} must be a list."
        for i, r in enumerate(rows):
            if not isinstance(r, dict):
                return f"{label} {i + 1} must be an object."
            for key in numbers:
                if not number(r.get(key)):
                    return f"{label} {i + 1}: {key} must be a number."
            for key in texts:
                if not text(r.get(key)):
                    return f"{label} {i + 1}: {key} must be text."
            # A layer's density is the mean of its readings: never alone.
            if section == "stratigraphy" and r.get("layer_density") is not None \
                    and r.get("layer_density_a") is None and r.get("layer_density_b") is None:
                return f"{label} {i + 1}: layer_density needs layer_density_a or layer_density_b."

    g = payload.get("ground") or {}
    if not number(g.get("veg_height")):
        return "Vegetation height must be a number."
    for key in _GROUND_TEXT:
        if not text(g.get(key)):
            return f"Ground {key.replace('_', ' ')} must be text."
    veg = g.get("vegetation")
    if veg is not None and not (isinstance(veg, list) and all(isinstance(v, str) for v in veg)):
        return "Vegetation must be a list of text values."
    samples = g.get("swe_samples")
    if samples is not None:
        if not isinstance(samples, list):
            return "swe_samples must be a list."
        for i, r in enumerate(samples):
            if not isinstance(r, dict):
                return f"SWE sample {i + 1} must be an object."
            if not text(r.get("sample")):
                return f"SWE sample {i + 1}: sample must be text."
            for key in ("depth", "swe", "density"):
                if not number(r.get(key)):
                    return f"SWE sample {i + 1}: {key} must be a number."

    sc = payload.get("ssa_calibration")
    if sc is not None:
        if not isinstance(sc, dict):
            return "ssa_calibration must be an object."
        for key in _SSA_CAL_TEXT:
            if not text(sc.get(key)):
                return f"SSA calibration {key.replace('_', ' ')} must be text."
        for key in ("spectralon", "calib_values"):
            vals = sc.get(key)
            if vals is not None and not (isinstance(vals, list) and all(_is_number(v) for v in vals)):
                return f"SSA calibration {key.replace('_', ' ')} must be a list of numbers."
    return _value_error(payload)


def _num_text(v):
    """Format a number the way the browser prints it: 1300, not 1300.0."""
    return str(int(v)) if isinstance(v, int) or v.is_integer() and abs(v) < 1e21 else str(v)


def _place_list(places, unit=" cm"):
    """"30, 20, 10 cm"; the first six, then "and 7 more". Mirrors placeList()."""
    more = f" and {len(places) - 6} more" if len(places) > 6 else ""
    return ", ".join(places[:6]) + unit + more


def _and_list(items):
    """"a", "a and b", "a, b and c"; the first six, then "and 7 more".
    Mirrors andList() in static/js/20_tables.js."""
    if len(items) > 6:
        return ", ".join(items[:6]) + f" and {len(items) - 6} more"
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _temperature_error(rows, hs):
    """The first temperature rule broken, worded as the form's Archive message.

    Rows are named by height and reading, not by position, and grouped by
    rule. Mirrors temperatureChecks() in static/js/80_layer_density.js.
    """
    too_high, too_low, too_cold, too_warm = [], [], [], []
    for r in rows:
        h, t = _number_or_none(r.get("height")), _number_or_none(r.get("temp"))
        if h is not None and hs and h > hs + ABOVE_SURFACE_CM:
            too_high.append(_num_text(h))
        if h is not None and h < GROUND_PROBE_MIN_CM:
            too_low.append(_num_text(h))
        if t is not None and not TEMP_MIN_C <= t <= TEMP_MAX_C:
            where = "with no height" if h is None else f"at {_num_text(h)} cm"
            reading = f"{'+' if t > 0 else ''}{_num_text(t)} °C {where}"
            (too_cold if t < TEMP_MIN_C else too_warm).append(reading)
    above = _num_text(ABOVE_SURFACE_CM)
    below = _num_text(-GROUND_PROBE_MIN_CM)
    for heights, what in ((too_high, f"more than {above} cm above the {_num_text(hs or 0)} cm snow surface"),
                          (too_low, f"more than {below} cm below the ground")):
        if heights:
            return _rows_are("Temperature height", heights, "is", "are", what)
    for readings, side in ((too_cold, "below"), (too_warm, "above")):
        if readings:
            return _values_are(("", ""), readings, f"{side} any plausible snow temperature")
    return None


def _ssa_error(rows, hs):
    """The first SSA height rule broken, worded as the form's Archive message.

    The §5–§7 band: more than ABOVE_SURFACE_CM above the surface is a typo. SSA
    measures snow, so a height below the ground is one too; only temperature
    takes soil readings. Mirrors ssaChecks() in static/js/80_layer_density.js.
    """
    too_high, below = [], []
    for r in rows:
        h = _number_or_none(r.get("height"))
        if h is None:
            continue
        if hs and h > hs + ABOVE_SURFACE_CM:
            too_high.append(_num_text(h))
        if h < 0:
            below.append(_num_text(h))
    for heights, what in ((too_high, f"more than {_num_text(ABOVE_SURFACE_CM)} cm above the "
                                     f"{_num_text(hs or 0)} cm snow surface"),
                          (below, "below the ground (0 cm)")):
        if heights:
            return _rows_are("SSA height", heights, "is", "are", what)
    return None


def _number_or_none(v):
    return v if _is_number(v) else None


def _rows_are(noun, places, one, many, what):
    """"Density interval 50–60 cm needs …", "Density intervals 50–60, 30–40 cm
    need …". Mirrors _intervalsAre() in static/js/80_layer_density.js."""
    plural = len(places) > 1
    return f"{noun}{'s' if plural else ''} {_place_list(places)} {many if plural else one} {what}."


def _values_are(nouns, items, what):
    """"Density 1000 kg/m³ in profile A at 100–90 cm is …", "Densities … and …
    are …". Mirrors _readingsAre() in static/js/80_layer_density.js."""
    plural = len(items) > 1
    noun = nouns[plural]
    return f"{noun + ' ' if noun else ''}{_and_list(items)} {'are' if plural else 'is'} {what}."


# §5–§7 tables: (payload key, row noun, (reading key, name), value nouns, unit,
# in range, range text). Mirrors _IV in static/js/80_layer_density.js.
_DENSITY_RANGE = "outside 1–917 kg/m³ (ice is 917)"
_INTERVAL_TABLES = (
    ("density", "Density interval",
     (("a", "profile A"), ("b", "profile B"), ("c", "profile Extra")),
     ("Density", "Densities"), " kg/m³", lambda v: 0 < v <= 917, _DENSITY_RANGE),
    ("lwc", "LWC interval", (("a", "profile A"), ("b", "profile B")),
     ("Permittivity", "Permittivities"), "", lambda v: 1 < v <= 12,
     "outside snow's range: above 1 (air), up to 12 (slush)"),
    ("stratigraphy", "Stratigraphy layer", (("layer_density_a", "ρA"), ("layer_density_b", "ρB")),
     ("Layer density", "Layer densities"), " kg/m³", lambda v: 0 < v <= 917, _DENSITY_RANGE),
)


def _interval_place(t, b):
    """"100–90", "40–?": an interval as the form's table shows it."""
    return "–".join("?" if v is None else _num_text(v) for v in (t, b))


def _interval_error(rows, hs, noun, readings, value_nouns, unit, in_range, range_text):
    """The first rule a §5–§7 table breaks, worded as the form's Archive message.

    Intervals are named as the table shows them and readings by value, profile
    and interval, grouped by rule. Mirrors intervalChecks() in
    static/js/80_layer_density.js.
    """
    inverted, too_high, below, outside = [], [], [], []
    for r in rows:
        t, b = _number_or_none(r.get("top")), _number_or_none(r.get("bottom"))
        place = _interval_place(t, b)
        if t is not None and b is not None and t <= b:
            inverted.append(place)
        # up to ABOVE_SURFACE_CM above the surface only warns, in the form
        if t is not None and hs and t > hs + ABOVE_SURFACE_CM:
            too_high.append(place)
        if (t is not None and t < 0) or (b is not None and b < 0):
            below.append(place)
        for key, name in readings:
            v = _number_or_none(r.get(key))
            if v is not None and not in_range(v):
                outside.append(f"{_num_text(v)}{unit} in {name} at {place} cm")
    for places, one, many, what in (
            (inverted, "needs", "need", "a top greater than the bottom"),
            (too_high, "starts", "start", f"more than {_num_text(ABOVE_SURFACE_CM)} cm above "
                                          f"the {_num_text(hs or 0)} cm snow surface"),
            (below, "goes", "go", "below the ground (0 cm)")):
        if places:
            return _rows_are(noun, places, one, many, what)
    if outside:
        return _values_are(value_nouns, outside, range_text)
    return None


def _site_limit_error(m):
    hs = m.get("total_depth")
    if hs is not None and hs < 0:
        return f"Total depth ({_num_text(hs)} cm) cannot be negative."
    if hs is not None and hs > HS_MAX_CM:
        return (f"Total depth ({_num_text(hs)} cm) exceeds {HS_MAX_CM} cm, "
                "deeper than any recorded seasonal snowpack.")
    for key, label, lo, hi, unit in _SITE_RANGES:
        v = m.get(key)
        if v is not None and not lo <= v <= hi:
            return f"{label} ({_num_text(v)}{unit}) must be between {lo} and {hi}{unit}."
    return None


# §3's interval board: (key, name, unit, in range, says). Depth and SWE are
# above 0, depth is within the total depth's own ceiling, and density is
# snow's, as in §5. A depth beyond the pit's only warns, in the form. Mirrors sweSampleChecks() in
# static/js/80_layer_density.js, wording included.
_SWE_SAMPLE_RULES = (("depth", "depth", " cm", lambda v: v > 0, "must be above 0"),
                     ("depth", "depth", " cm", lambda v: v <= HS_MAX_CM,
                      f"exceeds {HS_MAX_CM} cm, deeper than any recorded seasonal snowpack"),
                     ("swe", "SWE", " mm", lambda v: v > 0, "must be above 0"),
                     ("density", "density", " kg/m³", lambda v: 0 < v <= 917, "is " + _DENSITY_RANGE))


def _swe_sample_error(g):
    for r in g.get("swe_samples") or []:
        for key, name, unit, in_range, says in _SWE_SAMPLE_RULES:
            v = r.get(key)
            if v is not None and not in_range(v):
                return f"Interval board sample {r.get('sample')}: {name} ({_num_text(v)}{unit}) {says}."
    return None


def _dropdown_error(payload):
    for section, row_label, key, field_label, allowed in _DROPDOWNS:
        for i, r in enumerate(payload.get(section) or []):
            v = r.get(key)
            if v and v not in allowed:
                return f"{row_label} {i + 1}: {field_label} {v!r} is not one of the form's choices."
    return None


def _choice_error(payload):
    """A fixed-choice field (see _GROUND_CHOICES) holding another value."""
    m = payload.get("meta") or {}
    g = payload.get("ground") or {}
    sc = payload.get("ssa_calibration") or {}
    fields = [(m.get(k), _field_label(k), allowed) for k, allowed in _META_CHOICES.items()]
    fields += [(g.get(k), "Ground " + k.replace("_", " "), allowed)
               for k, allowed in _GROUND_CHOICES.items()]
    fields.append((sc.get("instrument"), "SSA instrument", SSA_INSTRUMENTS))
    for value, label, allowed in fields:
        if value and value not in allowed:
            return f"{label} {value!r} is not one of the form's choices."
    seen = set()
    for i, r in enumerate(g.get("swe_samples") or []):
        sample = r.get("sample")
        if sample not in SWE_SAMPLES:
            return f"SWE sample {i + 1}: sample must be A, B or C."
        if sample in seen:
            return f"SWE sample {sample} is given twice."
        seen.add(sample)
    return None


def _good_hhmm(value):
    """Same rule as goodTime() in the browser: four digits, HH<=23, MM<=59."""
    return bool(_HHMM_RE.match(value)) and int(value[:2]) <= 23 and int(value[2:]) <= 59


# A row that holds a position and nothing recorded at it is not a measurement:
# the form's "Fill every" and "Copy intervals" make them, and a skipped height
# leaves one. They are not saved or exported. The form names them before
# Archive and applies the same rule (rowState() in 20_tables.js).
# SSA's grain type is not counted: with no reading beside it, there is no SSA
# measurement to describe.
_RECORDED = {
    "temperature": ("temp",),
    "density": ("a", "b", "c"),
    "lwc": ("a", "b"),
    "ssa": ("signal", "reflectance", "ssa", "comments"),
}


def _records_something(section, r):
    return any(r.get(k) is not None and str(r.get(k)).strip() != ""
               for k in _RECORDED[section])


def drop_unmeasured_rows(payload):
    """Remove rows with nothing recorded, in place. Run after validation, so
    a refusal's row numbers still match the rows the form sent."""
    for section in _RECORDED:
        rows = payload.get(section)
        if not isinstance(rows, list):
            continue
        payload[section] = [r for r in rows
                            if not isinstance(r, dict) or _records_something(section, r)]
    return payload


def _validate_payload(payload):
    if not isinstance(payload, dict):
        return "Pit payload must be an object."
    try:
        _normalize_weather(payload)
        _normalize_ground(payload)
    except ValueError as exc:
        return str(exc)
    err = payload_shape_error(payload)
    if err:
        return err
    m = payload.get("meta") or {}
    missing = [label for key, label in _REQUIRED_META
               if not (m.get(key) or "").strip()]
    if missing:
        return "Missing required field(s): " + ", ".join(missing) + "."
    m["pit_id"] = m["pit_id"].strip()       # as save_pit() files it: a copy's two must agree
    if m.get("density_resolution_method") not in DENSITY_METHODS:
        return METHOD_REQUIRED
    date_text = m["date"].strip()
    try:
        if not _ISO_DATE_RE.match(date_text):
            raise ValueError
        _date.fromisoformat(date_text)
    except ValueError:
        return f"Date ({date_text}) must be a real date in YYYY-MM-DD form."
    sc = payload.get("ssa_calibration") or {}
    for value, label in ((m.get("pit_open_time"), "Pit open (Identity, HHMM)"),
                         (m.get("temp_time_start"), "Profile start (Temperature, HHMM)"),
                         (m.get("temp_time_end"), "Profile end (Temperature, HHMM)"),
                         (sc.get("measured_at"), "Calibration time (SSA, HHMM)")):
        if value and value.strip() and not _good_hhmm(value.strip()):
            return f"{label} must be a valid 24-hour time such as 0830."
    err = (_site_limit_error(m) or _dropdown_error(payload) or _choice_error(payload)
           or _swe_sample_error(payload.get("ground") or {}))
    if err:
        return err

    hs = m.get("total_depth")
    hs = hs if _is_number(hs) and hs > 0 else None
    # §5, §6, §7, then §4: the order of the form's Archive gate.
    for section, *rules in _INTERVAL_TABLES:
        err = _interval_error(payload.get(section) or [], hs, *rules)
        if err:
            return err
    # Heights run from 10 cm below the ground (soil readings, labelled "Soil
    # temperature" in the CSV header) to 10 cm above the recorded surface (an
    # uneven pit-wall surface); readings from -40 to +10 °C.
    err = _temperature_error(payload.get("temperature") or [], hs)
    if err:
        return err
    err = _ssa_error(payload.get("ssa") or [], hs)
    if err:
        return err

    for i, inst in enumerate(payload.get("instruments") or []):
        try:
            used = _instrument_used(inst.get("used"))
        except ValueError:
            return f"Instrument row {i + 1}: used must be Y, N, or unanswered."
        serial = (inst.get("sn") or "").strip()
        if used != "Y" and serial:
            return f"Instrument row {i + 1}: a serial number requires Used=Y."
        name = (inst.get("name") or "").strip()
        is_task = name in _TASK_CHECKLIST_NAMES
        if is_task and serial:
            # The form gives these rows no serial field.
            return f"Survey/documentation row {i + 1} cannot have a serial number."
        if m.get("no_instruments") and not is_task and used != "N":
            return f"Instrument row {i + 1} conflicts with 'No instruments used'."
        if m.get("no_tasks") and is_task and used != "N":
            return f"Survey/documentation row {i + 1} conflicts with 'No tasks done'."

    # §6 names the LWC sensor; §9's Digital LWC row must say one was used.
    # Mirrors _syncLwcRows() in static/js/10_instruments.js.
    lwc_inst = m.get("lwc_instrument") or ""
    if lwc_inst:
        if lwc_inst not in LWC_INSTRUMENTS:
            return ("LWC instrument must be " + ", ".join(LWC_INSTRUMENTS[:-1])
                    + " or " + LWC_INSTRUMENTS[-1] + ".")
        row = next((r for r in payload.get("instruments") or []
                    if (r.get("name") or "").strip() == LWC_CHECKLIST_ROW), None)
        if row is None or row.get("used") != "Y":
            return (f"LWC instrument is {lwc_inst}, but Instruments does not mark "
                    f"{LWC_CHECKLIST_ROW} used.")

    # §8's measurements were made with the SSA / NIR Box, so §9's row for it
    # must say it was used. Mirrors syncChecklistFromEvidence() in
    # static/js/10_instruments.js, which sets that row to Yes and locks it.
    if any(_records_something("ssa", r) for r in payload.get("ssa") or []):
        row = next((r for r in payload.get("instruments") or []
                    if (r.get("name") or "").strip() == SSA_CHECKLIST_ROW), None)
        if row is None or row.get("used") != "Y":
            return f"SSA measurements are recorded, but Instruments does not mark the {SSA_CHECKLIST_ROW} used."

    sc = payload.get("ssa_calibration") or {}
    ssa_name = (sc.get("instrument") or "").strip()
    if (sc.get("spectralon") or sc.get("calib_values")) and not ssa_name:
        return "Select the SSA instrument before archiving calibration data."
    return None


def _site_values(payload, owner, raw_json, campaign_id):
    m = payload.get("meta") or {}
    g = payload.get("ground") or {}
    wx = payload.get("weather") or {}
    unit = (m.get("gps_uncertainty_unit") or "m").lower()
    unc = m.get("gps_uncertainty")
    if unc is not None:
        if unit == "cm":
            unc /= 100.0
        elif unit == "ft":
            unc *= 0.3048
    return {
        "pit_id": (m.get("pit_id") or "").strip(), "owner": owner,
        "raw_json": raw_json, "campaign_id": campaign_id,
        "location": m.get("location"), "site": m.get("site"),
        "date": m.get("date"), "pit_open_time": m.get("pit_open_time"),
        "temp_time_start": m.get("temp_time_start"),
        "temp_time_end": m.get("temp_time_end"),
        "total_depth_cm": m.get("total_depth"),
        "utm_easting": m.get("utm_easting"), "utm_northing": m.get("utm_northing"),
        "utm_zone_number": m.get("utm_zone_number"),
        "utm_hemisphere": m.get("utm_hemisphere"),
        "latitude": m.get("latitude"), "longitude": m.get("longitude"),
        "coord_source": m.get("coord_source"), "elevation_m": m.get("elevation"),
        "slope_angle_deg": m.get("slope_angle"), "recorded_by": m.get("recorded_by"),
        "surveyors": m.get("surveyors"), "gps_device": m.get("gps_device"),
        "gps_uncertainty_m": unc, "precip_rate": _weather_text(wx.get("precip_rate")),
        "precip_type": _weather_text(wx.get("precip_type")),
        "sky_condition": _weather_text(wx.get("sky")),
        "wind": _weather_text(wx.get("wind")), "ground_condition": _weather_text(g.get("condition")),
        "ground_roughness": g.get("roughness"), "tree_canopy": g.get("canopy"),
        "snow_cover_condition": g.get("snow_cover"),
        "standing_water": g.get("standing_water"),
        "vegetation": ",".join(g.get("vegetation") or []),
        "veg_height_cm": g.get("veg_height"),
        "swe_melt_evidence": g.get("melt_evidence"),
        "density_cutter": m.get("density_cutter"),
        "density_resolution_method": m["density_resolution_method"],
        "comments": m.get("comments"), "comment_weather": m.get("comment_weather"),
        "comment_hardness": m.get("comment_hardness"),
        "comment_misc": m.get("comment_misc"),
    }


def _write_children(conn, payload, site_id):
    m = payload.get("meta") or {}
    g = payload.get("ground") or {}
    sc = payload.get("ssa_calibration") or {}
    ssa_name = (sc.get("instrument") or "").strip()
    # -- observers ---------------------------------------------------
    def get_or_create_observer(name):
        name = (name or "").strip()
        if not name:
            return None
        row = conn.execute(
            "SELECT observer_id FROM observers WHERE name = ?", (name,)).fetchone()
        if row:
            return row[0]
        return conn.execute(
            "INSERT INTO observers (name) VALUES (?)", (name,)).lastrowid

    rb = get_or_create_observer(m.get("recorded_by"))
    if rb:
        conn.execute("""INSERT OR IGNORE INTO site_observers
            (site_id, observer_id, role) VALUES (?,?,'recorder')""", (site_id, rb))
    for name in (m.get("surveyors") or "").split(","):
        oid = get_or_create_observer(name)
        if oid:
            conn.execute("""INSERT OR IGNORE INTO site_observers
                (site_id, observer_id, role) VALUES (?,?,'surveyor')""", (site_id, oid))

    # -- instruments ---------------------------------------------------
    def get_or_create_instrument(name):
        name = (name or "").strip()
        if not name:
            return None
        row = conn.execute(
            "SELECT instrument_id FROM instruments WHERE name = ?", (name,)).fetchone()
        if row:
            return row[0]
        return conn.execute(
            "INSERT INTO instruments (name) VALUES (?)", (name,)).lastrowid

    for inst in (payload.get("instruments") or []):
        iid = get_or_create_instrument(inst.get("name"))
        if iid is None:
            continue
        used = _instrument_used(inst.get("used"))
        serial = (inst.get("sn") or "").strip() or None
        if used != "Y":
            serial = None
        conn.execute("""INSERT OR REPLACE INTO site_instruments
            (site_id, instrument_id, serial_number, used) VALUES (?,?,?,?)""",
            (site_id, iid, serial, used))

    # -- temperature layers -------------------------------------------
    # Profile start/end times attach to the top and bottom of the
    # sorted profile. A SINGLE measurement is both the first and last
    # row, so it carries "start/end" combined (or whichever exists) —
    # previously the end time silently won and the start was lost.
    t_start = m.get("temp_time_start") or ""
    t_end = m.get("temp_time_end") or ""
    trows = sorted(
        (payload.get("temperature") or []),
        key=lambda r: (r.get("height") if r.get("height") is not None else -1e9),
        reverse=True)
    n_t = len(trows)
    for idx, r in enumerate(trows):
        if n_t == 1:
            tr_time = f"{t_start}/{t_end}" if (t_start and t_end) else (t_start or t_end)
        elif idx == 0:
            tr_time = t_start
        elif idx == n_t - 1:
            tr_time = t_end
        else:
            tr_time = ""
        conn.execute("""INSERT INTO layers (site_id, kind, height_cm, value_a, time_recorded)
            VALUES (?,?,?,?,?)""",
            (site_id, "temperature", r.get("height"), r.get("temp"), tr_time))

    # -- density layers ------------------------------------------------
    for r in (payload.get("density") or []):
        conn.execute("""INSERT INTO layers
            (site_id, kind, top_cm, bottom_cm, value_a, value_b, value_c)
            VALUES (?,?,?,?,?,?,?)""",
            (site_id, "density", r.get("top"), r.get("bottom"),
             r.get("a"), r.get("b"), r.get("c")))

    # -- Interval board SWE samples (A/B/C) ------------------------------
    for sm in (g.get("swe_samples") or []):
        if sm.get("sample") not in ("A", "B", "C"):
            continue
        conn.execute("""INSERT OR REPLACE INTO swe_samples
            (site_id, sample, depth_cm, swe_mm, density_kgm3)
            VALUES (?,?,?,?,?)""",
            (site_id, sm["sample"], sm.get("depth"), sm.get("swe"), sm.get("density")))

    # -- LWC layers ----------------------------------------------------
    # Linked to the sensor §6 names (get-or-created). None chosen -> NULL,
    # never a fabricated attribution. The sensor and its serial also land in
    # site_instruments so the per-pit SN is preserved.
    lwc_name = (m.get("lwc_instrument") or "").strip()
    lwc_inst = get_or_create_instrument(lwc_name) if lwc_name else None
    if lwc_inst is not None:
        conn.execute("""INSERT OR REPLACE INTO site_instruments
            (site_id, instrument_id, serial_number, used)
            VALUES (?,?,?,?)""",
            (site_id, lwc_inst, (m.get("lwc_device_sn") or "").strip(), "Y"))
    for r in (payload.get("lwc") or []):
        conn.execute("""INSERT INTO layers
            (site_id, kind, top_cm, bottom_cm, value_a, value_b, instrument_id)
            VALUES (?,?,?,?,?,?,?)""",
            (site_id, "lwc", r.get("top"), r.get("bottom"),
             r.get("a"), r.get("b"), lwc_inst))

    # -- stratigraphy layers --------------------------------------------
    # layer_density_kgm3 is the optional per-layer density (§7 toggle);
    # measured-only, like everything else in the DB.
    #
    # value_a / value_b carry the TWO readings the mean came from.
    # Only the mean used to be stored, so a query against the database
    # could see 285 but never the 280 and 290 behind it — while §5,
    # writing to these very columns on its own rows, kept both. The
    # asymmetry was invisible because the round trip still worked: the
    # form reloads from raw_json, which holds everything. Anyone
    # reaching the data by SQL — which is the point of having tables —
    # got the derived number and no way back to the measurements.
    for r in (payload.get("stratigraphy") or []):
        conn.execute("""INSERT INTO layers
            (site_id, kind, top_cm, bottom_cm,
             value_a, value_b,
             grain_size_min_mm, grain_size_max_mm, grain_size_avg_mm,
             grain_type, hand_hardness, manual_wetness,
             layer_density_kgm3, comments)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (site_id, "stratigraphy", r.get("top"), r.get("bottom"),
             r.get("layer_density_a"), r.get("layer_density_b"),
             r.get("gmin"), r.get("gmax"), r.get("gavg"),
             r.get("gtype"), r.get("hardness"), r.get("wetness"),
             r.get("layer_density"), r.get("comments")))

    # -- SSA -----------------------------------------------------------
    # The SSA device (IceCube/IRIS/IRIS2, seeded — get_or_create is the
    # backstop for a new device name). When NO device was selected the
    # rows store NULL rather than a fabricated attribution; calibration
    # data without a device was already rejected before the transaction.
    ssa_inst_id = get_or_create_instrument(ssa_name) if ssa_name else None
    for r in (payload.get("ssa") or []):
        conn.execute("""INSERT INTO layers
            (site_id, kind, height_cm, signal_v, reflectance_pct, ssa_m2kg,
             grain_type, comments, instrument_id)
            VALUES (?,?,?,?,?,?,?,?,?)""",
            (site_id, "ssa", r.get("height"), r.get("signal"),
             r.get("reflectance"), r.get("ssa"),
             r.get("grain_type"), r.get("comments"), ssa_inst_id))

    spec = sc.get("spectralon") or []
    calv = sc.get("calib_values") or []
    op = (sc.get("operator") or "").strip() or None
    for i in range(max(len(spec), len(calv))):
        conn.execute("""INSERT INTO ssa_calibration
            (site_id, instrument_id, operator,
             spectralon_level, calib_value_v, measured_at, notes)
            VALUES (?,?,?,?,?,?,?)""",
            (site_id, ssa_inst_id, op,
             spec[i] if i < len(spec) else None,
             calv[i] if i < len(calv) else None,
             sc.get("measured_at"), sc.get("notes") if i == 0 else ""))


def _new_site_id(payload):
    """The site_id a new pit's form chose for it, or None."""
    try:
        return str(uuid.UUID(payload.get("new_site_id")))
    except (ValueError, TypeError, AttributeError):
        return None


def sent_before(payload):
    """The pit this very form archived already, as its site_id, when the answer
    to that never came: a phone put away, weak Wi-Fi, a browser that sends a
    request again by itself. Else None. Another Pit ID is another pit, whatever
    the form says: two tabs can start from one draft."""
    site_id = _new_site_id(payload)
    conn = get_conn()
    try:
        known = site_id and conn.execute(
            "SELECT 1 FROM sites WHERE site_id=? AND owner=? AND pit_id=?",
            (site_id, current_user(), (payload["meta"].get("pit_id") or "").strip())).fetchone()
    finally:
        conn.close()
    return site_id if known else None


def save_pit(payload, site_id=None, pending_export_folder=None):
    """Create a pending first archive or update a loaded pit in place.

    Returns ``("ok", info)`` where info contains site_id/pit_id/updated, or
    ``("exists", info)`` for a new form whose human pit_id is already owned by
    the current user.  A caller must finalize ``pending_export_folder`` only
    after filesystem publication succeeds.
    """
    err = _validate_payload(payload)
    if err:
        return "error", err
    try:
        manifest = _attachment_manifest(payload)
    except ValueError as exc:
        return "error", str(exc)
    # Mutates the caller's payload: the export published from it after this
    # leaves the same rows out as the database and raw_json.
    drop_unmeasured_rows(payload)
    owner = current_user()
    m = payload.get("meta") or {}
    pid = (m.get("pit_id") or "").strip()
    raw = {k: v for k, v in payload.items() if k not in NOT_RECORD}
    raw_json = json.dumps(raw, separators=(",", ":"), ensure_ascii=False)
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        existing = None
        if site_id:
            existing = conn.execute(
                "SELECT site_id, owner, export_folder FROM sites WHERE site_id=?",
                (site_id,)).fetchone()
            if not existing or existing[1] != owner:
                conn.execute("ROLLBACK")
                return "error", "Loaded pit was not found or is not owned by this account."
            duplicate = conn.execute(
                "SELECT site_id FROM sites WHERE owner=? AND pit_id=? AND site_id<>?",
                (owner, pid, site_id)).fetchone()
            if duplicate:
                conn.execute("ROLLBACK")
                return "error", f"Pit ID '{pid}' is already used by another saved pit."
        else:
            duplicate = conn.execute(
                "SELECT site_id FROM sites WHERE owner=? AND pit_id=?",
                (owner, pid)).fetchone()
            if duplicate:
                conn.execute("ROLLBACK")
                return "exists", {"site_id": duplicate[0], "pit_id": pid}
            site_id = _new_site_id(payload)
            if not site_id or conn.execute(     # never one that was somebody's, or was deleted
                    """SELECT 1 FROM sites WHERE site_id=:id UNION ALL
                       SELECT 1 FROM deleted_pits WHERE site_id=:id UNION ALL
                       SELECT 1 FROM forgotten_pits WHERE site_id=:id""", {"id": site_id}).fetchone():
                site_id = str(uuid.uuid4())

        camp_name = campaign_for(m)
        conn.execute("INSERT OR IGNORE INTO campaigns (name) VALUES (?)", (camp_name,))
        campaign_id = conn.execute(
            "SELECT campaign_id FROM campaigns WHERE name=?", (camp_name,)).fetchone()[0]
        values = _site_values(payload, owner, raw_json, campaign_id)

        if existing:
            moves = moves_for(conn, site_id, payload)   # against the version that is still here
            if moves:
                refile(conn, site_id, os.path.join(EXPORT_DIR, existing[2] or ""),
                       lambda _digest, layer: moves.get(layer))
            assignments = ", ".join(f'"{c}"=?' for c in values)
            conn.execute(
                f"UPDATE sites SET {assignments}, pending_export_folder=?, "
                "updated_at=datetime('now') WHERE site_id=?",
                [*values.values(), pending_export_folder, site_id])
            for table in ("site_observers", "site_instruments", "layers",
                          "ssa_calibration", "swe_samples"):
                conn.execute(f"DELETE FROM {table} WHERE site_id=?", (site_id,))
        else:
            cols = ["site_id", *values.keys(), "export_folder", "pending_export_folder"]
            qcols = ", ".join(f'"{c}"' for c in cols)
            conn.execute(
                f"INSERT INTO sites ({qcols}) VALUES ({','.join('?' for _ in cols)})",
                [site_id, *values.values(), None, pending_export_folder])

        _write_children(conn, payload, site_id)
        _sync_attachment_manifest(conn, site_id, manifest)
        revision = record_revision(conn, site_id, owner, raw)
        conn.execute("COMMIT")
        return "ok", {"site_id": site_id, "pit_id": pid, "updated": bool(existing),
                      "export_folder": existing[2] if existing else None,
                      "pending_export_folder": pending_export_folder,
                      "revision_id": revision["revision_id"],
                      "revision_number": revision["revision_number"],
                      "revision_created": revision["created"]}
    except ValueError as exc:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        return "error", str(exc)
    except Exception as exc:
        said = unforeseen(logging.getLogger(__name__), "pit persistence failed",
                          "Something went wrong, but your work is still here.")
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        return "error", disk_problem(exc, DATA_DIR) or said
    finally:
        conn.close()


def finalize_export(site_id, export_folder):
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT owner FROM sites WHERE site_id=?", (site_id,)).fetchone()
        if not row or row[0] != current_user():
            conn.execute("ROLLBACK")
            return False
        conn.execute(
            "UPDATE sites SET export_folder=?, pending_export_folder=NULL, "
            "updated_at=datetime('now') WHERE site_id=?",
            (export_folder, site_id))
        conn.execute("COMMIT")
        return True
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()


def get_site_state(site_id, include_raw=False):
    conn = get_conn()
    try:
        cols = "site_id, pit_id, owner, export_folder, pending_export_folder, current_revision_id"
        if include_raw:
            cols += ", raw_json"
        row = conn.execute(
            f"SELECT {cols} FROM sites WHERE site_id=? AND owner=?",
            (site_id, current_user())).fetchone()
        if not row:
            return None
        keys = ["site_id", "pit_id", "owner", "export_folder", "pending_export_folder",
                "revision_id"]
        if include_raw:
            keys.append("raw_json")
        return dict(zip(keys, row))
    finally:
        conn.close()


def changed_since(site_id, base_revision_id, payload):
    """The pit's current revision, as {"revision_id", "created_at"}, when it
    is not ``base_revision_id``, the one the form opened, and records
    something other than ``payload``; else None. A retry of the form's own
    save, whose answer never came, or the same edit made twice, is no change."""
    conn = get_conn()
    try:
        row = conn.execute(
            """SELECT r.revision_id, r.record_hash, r.created_at FROM sites s
               JOIN site_revisions r ON r.revision_id=s.current_revision_id
               WHERE s.site_id=? AND s.owner=?""", (site_id, current_user())).fetchone()
    finally:
        conn.close()
    if not row or row[0] == base_revision_id:
        return None
    mine = json.loads(json.dumps(payload))
    drop_unmeasured_rows(mine)                    # as save_pit() records it
    if record_hash({k: v for k, v in mine.items() if k not in NOT_RECORD}) == row[1]:
        return None
    return {"revision_id": row[0], "created_at": row[2]}


def folder_holder(folder, site_id=None):
    """The pit other than ``site_id`` whose folder, published or pending, is
    ``folder`` but for capitals, as {"pit_id", "mine"}; else None. Folder
    names are safe_name's ASCII, which SQLite's lower() folds as a disk that
    ignores capitals (macOS, Windows) would."""
    conn = get_conn()
    try:
        row = conn.execute(
            """SELECT pit_id, owner FROM sites WHERE site_id IS NOT ?
               AND (lower(export_folder)=lower(?) OR lower(pending_export_folder)=lower(?))""",
            (site_id, folder, folder)).fetchone()
    finally:
        conn.close()
    return {"pit_id": row[0], "mine": row[1] == current_user()} if row else None


def attachment_upload_summary(site_id):
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT status,COUNT(*) FROM attachment_uploads u
               JOIN sites s ON s.site_id=u.site_id
               WHERE u.site_id=? AND s.owner=? GROUP BY status""",
            (site_id, current_user())).fetchall()
        out = {"pending": 0, "stored": 0, "cancelled": 0}
        out.update({status: count for status, count in rows})
        out["total"] = sum(out.values())
        return out
    finally:
        conn.close()


def list_attachment_uploads(site_id, include_cancelled=False):
    conn = get_conn()
    try:
        where = "" if include_cancelled else " AND u.status<>'cancelled'"
        rows = conn.execute(
            """SELECT u.queue_id,u.category,u.original_filename,u.mime_type,
                      u.size_bytes,u.client_sha256,u.top_cm,u.bottom_cm,u.status,
                      u.attachment_id,u.last_error,u.publication_state,
                      u.created_at,u.updated_at
               FROM attachment_uploads u JOIN sites s ON s.site_id=u.site_id
               WHERE u.site_id=? AND s.owner=?""" + where +
            " ORDER BY u.created_at,u.queue_id",
            (site_id, current_user())).fetchall()
        keys = ["queue_id","category","filename","mime_type","size_bytes",
                "sha256","top_cm","bottom_cm","status","attachment_id",
                "last_error","publication_state","created_at","updated_at"]
        return [dict(zip(keys, row)) for row in rows]
    finally:
        conn.close()


def cancel_attachment_upload(site_id, queue_id):
    qid = normalize_queue_id(queue_id)
    # Resolve a lost-response publication before deciding whether this item is
    # still cancellable. A stored photograph must go through safe deletion.
    from .attachment_storage import recover_upload
    try:
        recover_upload(qid, current_user())
    except Exception:
        pass
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """SELECT u.status,u.publication_state FROM attachment_uploads u
               JOIN sites s ON s.site_id=u.site_id
               WHERE u.queue_id=? AND u.site_id=? AND s.owner=?""",
            (qid, site_id, current_user())).fetchone()
        if not row:
            conn.execute("ROLLBACK")
            return {"ok": True, "absent": True, "queue_id": qid}
        if row[0] == "stored":
            conn.execute("ROLLBACK")
            return {"ok": False, "stored": True, "queue_id": qid,
                    "msg": "This photograph is already stored; use attachment deletion instead."}
        if row[1] is not None:
            conn.execute("ROLLBACK")
            return {"ok": False, "recoverable": True, "queue_id": qid,
                    "msg": "This photograph has an unfinished storage operation. Retry recovery first."}
        conn.execute(
            """UPDATE attachment_uploads SET status='cancelled',last_error=NULL,
               publication_state=NULL,staged_relpath=NULL,target_relpath=NULL,
               server_sha256=NULL,updated_at=datetime('now') WHERE queue_id=?""",
            (qid,))
        conn.execute("COMMIT")
        return {"ok": True, "cancelled": True, "queue_id": qid}
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()


def load_pit(site_id, state=None):
    """The pit's stored form payload, as (payload, None), or (None, message).
    ``state`` is get_site_state(site_id, include_raw=True) when the caller
    needs the revision too: one read gives both, so they agree."""
    state = state or get_site_state(site_id, include_raw=True)
    if not state:
        return None, "Pit not found."
    if state["pending_export_folder"] is not None:
        return None, "This pit has an archive operation that needs recovery."
    if not state["raw_json"]:
        return None, "Pit has no stored form payload."
    try:
        return json.loads(state["raw_json"]), None
    except Exception:
        logging.getLogger(__name__).exception("stored pit payload is invalid JSON")
        return None, "The stored pit payload is unreadable; recovery is required."


# One page of the pit list on Home; also the most one request may ask for.
PIT_PAGE = 50


def _like_pattern(value):
    """Literal substring search pattern for SQLite LIKE.

    Percent and underscore are useful characters in field identifiers, so a
    user searching for them should not accidentally turn them into SQL
    wildcards. Exclamation mark is the explicit ESCAPE character below.
    """
    escaped = str(value).replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return "%" + escaped + "%"


def _search_fold(value):
    """Case-fold for pit search, for every alphabet.

    SQLite's lower() and LIKE fold only A-Z, so "émilie" missed "Émilie" and
    "cañón" missed "CAÑÓN". NFC first, so an accent typed as a separate
    combining mark (as some keyboards and macOS file names produce) matches
    the same letter typed precomposed.
    """
    return unicodedata.normalize("NFC", value).casefold() if isinstance(value, str) else value


def search_pits(*, limit=PIT_PAGE, offset=0, query=""):
    """One page of the current owner's archived pits, campaign by campaign.

    Home groups them by campaign, so each campaign's pits come together: the
    campaign with the newest pit first, and its pits newest observation first.
    ``query``'s words each match site, location, observers, date, campaign or
    Pit ID, ignoring case. Pits whose archive was interrupted are left out: Home lists
    them under Needs attention via :func:`list_pending_pits`. The owner
    predicate is always present and cannot be supplied by the client.
    """
    limit = max(1, min(int(limit), PIT_PAGE))
    offset = max(0, int(offset))
    query = (query or "").strip()[:200]

    where = ["s.owner=?", "s.pending_export_folder IS NULL"]
    params = [current_user()]
    # Every word has to match, each in any field: "ridge 2026".
    for word in _search_fold(query).split():
        pattern = _like_pattern(word)
        where.append("""(
            cp_fold(s.pit_id) LIKE ? ESCAPE '!'
            OR cp_fold(COALESCE(s.site,'')) LIKE ? ESCAPE '!'
            OR cp_fold(COALESCE(s.location,'')) LIKE ? ESCAPE '!'
            OR cp_fold(COALESCE(c.name,'')) LIKE ? ESCAPE '!'
            OR cp_fold(COALESCE(s.date,'')) LIKE ? ESCAPE '!'
            OR cp_fold(COALESCE(s.recorded_by,'')) LIKE ? ESCAPE '!'
            OR cp_fold(COALESCE(s.surveyors,'')) LIKE ? ESCAPE '!'
            OR EXISTS (
                SELECT 1 FROM site_observers so
                JOIN observers o ON o.observer_id=so.observer_id
                WHERE so.site_id=s.site_id
                  AND cp_fold(o.name) LIKE ? ESCAPE '!'
            )
        )""")
        params.extend([pattern] * 8)

    where_sql = " AND ".join(where)
    conn = get_conn()
    conn.create_function("cp_fold", 1, _search_fold, deterministic=True)
    try:
        # How many each campaign has, and its newest. Not a window function in the
        # query below: Ubuntu 18.04's SQLite has none (tests/test_sqlite_guard.py).
        found = conn.execute(
            f"""SELECT s.campaign_id, COUNT(*), MAX(s.date)
                  FROM sites s LEFT JOIN campaigns c ON c.campaign_id=s.campaign_id
                 WHERE {where_sql} GROUP BY s.campaign_id""", params).fetchall()
        total = sum(r[1] for r in found)
        conn.create_function("cp_newest", 1, {r[0]: r[2] for r in found}.get)
        rows = conn.execute(
            f"""SELECT s.site_id, s.pit_id, s.location, s.site, s.date,
                       COALESCE(s.updated_at, s.created_at), c.name,
                       s.recorded_by, s.surveyors, s.total_depth_cm, s.density_resolution_method,
                       (SELECT COUNT(*) FROM attachment_uploads u
                         WHERE u.site_id=s.site_id AND u.status='pending'),
                       (SELECT COUNT(*) FROM attachments a
                         WHERE a.site_id=s.site_id AND a.pending_delete=0),
                       (SELECT COUNT(*) FROM attachments a
                         WHERE a.site_id=s.site_id AND a.pending_delete=0
                           AND COALESCE(a.storage_status,'stored')='missing')
                  FROM sites s LEFT JOIN campaigns c ON c.campaign_id=s.campaign_id
                 WHERE {where_sql}
                 ORDER BY cp_newest(s.campaign_id) DESC,
                          c.name COLLATE NOCASE ASC, s.campaign_id,
                          s.date DESC, s.pit_id COLLATE NOCASE ASC
                 LIMIT ? OFFSET ?""", [*params, limit, offset]).fetchall()
        pits = [{
            "site_id": r[0], "pit_id": r[1], "location": r[2], "site": r[3],
            "date": r[4], "updated_at": r[5], "campaign": r[6],
            "recorded_by": r[7], "surveyors": r[8], "total_depth": r[9], "pending_photos": r[11],
            "attachment_count": r[12], "missing_attachments": r[13],
        } for r in rows]
        _add_swe(conn, pits, {r[0]: r[10] for r in rows})
        return {
            "pits": pits, "total": total, "limit": limit, "offset": offset,
            "has_more": offset + len(pits) < total,
        }
    finally:
        conn.close()


def known_locations():
    """The Locations of the owner's archived pits, by name, each with the
    median of its pits' coordinates (None when none has any), for §1's list.
    "Togwotee pass" and "Togwotee Pass" are one, as last spelled."""
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT TRIM(location), latitude, longitude FROM sites
                WHERE owner=? AND pending_export_folder IS NULL
                  AND TRIM(COALESCE(location,''))<>''
                ORDER BY created_at, rowid""", (current_user(),)).fetchall()
    finally:
        conn.close()
    points, spelled = {}, {}
    for name, lat, lon in rows:
        key = " ".join(_search_fold(name).split())
        spelled[key] = name
        points.setdefault(key, [])
        if lat is not None and lon is not None:
            points[key].append((lat, lon))
    return [{"name": spelled[name],
             "lat": statistics.median(p[0] for p in at) if at else None,
             "lon": statistics.median(p[1] for p in at) if at else None}
            for name, at in sorted(points.items())]


def last_pit():
    """The crew and instruments of the pit the owner archived last, which a new
    pit offers to start with; None before the first."""
    conn = get_conn()
    try:
        row = conn.execute(
            """SELECT site_id FROM sites WHERE owner=? AND pending_export_folder IS NULL
                ORDER BY created_at DESC, rowid DESC LIMIT 1""", (current_user(),)).fetchone()
    finally:
        conn.close()
    pit = load_pit(row[0])[0] if row else None
    if not pit:
        return None
    meta = pit.get("meta") or {}
    return {"site": meta.get("site"), "date": meta.get("date"),
            **{key: meta.get(key) or "" for key in
               ("recorded_by", "surveyors", "gps_device", "lwc_instrument", "lwc_device_sn")},
            "gps_uncertainty": meta.get("gps_uncertainty"),
            "gps_uncertainty_unit": meta.get("gps_uncertainty_unit") or "m",
            "instruments": [{"name": i.get("name"), "sn": i.get("sn") or ""}
                            for i in pit.get("instruments") or [] if i.get("used") == "Y"]}


def _add_swe(conn, pits, methods):
    """Give each listed pit the SWE its density CSV reports."""
    found = {p["site_id"]: {"stratigraphy": [], "density": []} for p in pits}
    if not found:
        return
    for site_id, kind, top, bottom, a, b, c, grain, layer_density in conn.execute(
            f"""SELECT site_id, kind, top_cm, bottom_cm, value_a, value_b, value_c,
                       grain_type, layer_density_kgm3
                  FROM layers WHERE kind IN ('stratigraphy','density')
                   AND site_id IN ({','.join('?' * len(found))}) ORDER BY layer_id""", list(found)):
        found[site_id][kind].append(
            {"top": top, "bottom": bottom, "gtype": grain, "layer_density": layer_density}
            if kind == "stratigraphy" else {"top": top, "bottom": bottom, "a": a, "b": b, "c": c})
    for pit in pits:
        rows = found[pit["site_id"]]
        try:
            pit["swe"] = analyze(rows["density"], pit["total_depth"], rows["stratigraphy"],
                                 method=methods[pit["site_id"]])["swe"]
        except DensityValidationError:
            pit["swe"] = None


def workspace_summary():
    """What on Home needs the owner: interrupted archives and missing files.

    The authenticated owner predicate is applied inside the repository, so the
    browser cannot request another owner's summary. Photos queued in the
    browser are counted there, since the server cannot see them.
    """
    conn = get_conn()
    try:
        missing_attachments = conn.execute(
            """SELECT COUNT(*) FROM attachments a
               JOIN sites s ON s.site_id=a.site_id
               WHERE s.owner=? AND a.pending_delete=0
                 AND COALESCE(a.storage_status,'stored')='missing'""",
            (current_user(),)).fetchone()[0]
    finally:
        conn.close()
    return {"recovery": list_pending_pits(), "missing_attachments": missing_attachments}


def list_pending_pits(limit=25):
    """The owner's pits whose archive was interrupted, most recent first."""
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT site_id, pit_id, site, location, date, export_folder,
                      pending_export_folder, updated_at
               FROM sites WHERE owner=? AND pending_export_folder IS NOT NULL
               ORDER BY COALESCE(updated_at, created_at) DESC LIMIT ?""",
            (current_user(), limit)).fetchall()
        return [{"site_id": r[0], "pit_id": r[1], "site": r[2], "location": r[3],
                 "date": r[4], "export_folder": r[5], "pending_export_folder": r[6],
                 "updated_at": r[7]} for r in rows]
    finally:
        conn.close()
