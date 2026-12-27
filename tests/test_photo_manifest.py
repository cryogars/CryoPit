"""Server-side expected-photo manifest and idempotent upload tests.

Runs without Flask by importing the real HTTP module behind a tiny decorator /
request stub.  Database, archive lifecycle, filesystem writes, upload route and
retry logic are production code.
"""
from __future__ import annotations

import hashlib
import io
import importlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import types
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="cryopit-photo-manifest-"))
os.environ["CRYOPIT_DATA_DIR"] = str(TMP)
DB_FILE = str(TMP / "cryopit.db")
EXPORTS_DIR = str(TMP / "exports")

PKG = "_cryopit_photo_manifest_test"
pkg = types.ModuleType(PKG)
pkg.__path__ = [str(ROOT / "cryopit")]
pkg.__version__ = "test"   # what the package root gives its modules
sys.modules[PKG] = pkg


class _Blueprint:
    def __init__(self, *_a, **_k):
        pass

    @staticmethod
    def _decorator(*_a, **_k):
        return lambda fn: fn

    get = post = before_app_request = after_request = _decorator


class _Abort(RuntimeError):
    pass


def _abort(code, description=None):
    raise _Abort(f"{code}: {description}")


request = types.SimpleNamespace(
    form={}, files={}, headers={}, path="", method="POST",
    get_json=lambda silent=True: None,
)
flask_stub = types.ModuleType("flask")
flask_stub.Blueprint = _Blueprint
flask_stub.Response = lambda body=None, **kwargs: (body, kwargs)
flask_stub.abort = _abort
flask_stub.jsonify = lambda obj=None, **kwargs: obj if obj is not None else kwargs
flask_stub.request = request
flask_stub.send_file = lambda path, **kwargs: (path, kwargs)
flask_stub.has_request_context = lambda: False
sys.modules["flask"] = flask_stub

config = importlib.import_module(f"{PKG}.config")
db = importlib.import_module(f"{PKG}.db")
repository = importlib.import_module(f"{PKG}.repository")
lifecycle = importlib.import_module(f"{PKG}.archive_lifecycle")
web = importlib.import_module(f"{PKG}.web")


class Upload:
    def __init__(self, data: bytes, filename: str):
        self._data = data
        self.filename = filename
        self.stream = io.BytesIO(data)

    def read(self, size=-1):
        return self.stream.read(size)


def payload(pid="PHOTO", manifest=None):
    p = {
        "meta": {
            "pit_id": pid, "campaign": "WY2026", "date": "2026-02-10",
            "location": "Grand Mesa", "site": "Upper Ridge",
            "total_depth": 100, "recorded_by": "A", "surveyors": "B",
            "density_resolution_method": "interval_precedence",
            "no_instruments": False, "no_tasks": False,
        },
        "weather": {}, "ground": {},
        "temperature": [], "density": [], "lwc": [],
        "stratigraphy": [], "ssa": [], "ssa_calibration": {},
        "instruments": [],
    }
    if manifest is not None:
        p["attachment_manifest"] = manifest
    return p


def render_ok(_payload):
    return b"\x89PNG\r\n\x1a\nTEST", b"%PDF-1.4\nTEST"


def reset():
    db_path = Path(DB_FILE)
    if db_path.exists():
        db_path.unlink()
    exports = Path(EXPORTS_DIR)
    if exports.exists():
        shutil.rmtree(exports)
    db.init_db()


def manifest_row(data: bytes, *, category="pitwall", filename="wall.jpg",
                 top=None, bottom=None, queue_id=None):
    return {
        "queue_id": queue_id or str(uuid.uuid4()),
        "category": category,
        "filename": filename,
        "mime_type": "image/jpeg",
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "top_cm": top,
        "bottom_cm": bottom,
    }


def call_attach(site_id, row, data):
    request.form = {
        "category": row["category"],
        "queue_id": row["queue_id"],
    }
    if row.get("top_cm") is not None:
        request.form["top_cm"] = str(row["top_cm"])
    if row.get("bottom_cm") is not None:
        request.form["bottom_cm"] = str(row["bottom_cm"])
    request.files = {"file": Upload(data, row["filename"])}
    result = web.api_attach(site_id)
    if isinstance(result, tuple):
        return result[0], result[1]
    return result, 200


def test_schema_has_durable_upload_manifest():
    reset()
    conn = sqlite3.connect(DB_FILE)
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(attachment_uploads)")}
        assert {"queue_id", "site_id", "status", "attachment_id", "client_sha256"} <= cols
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        conn.close()


def test_archive_registers_expected_photos_but_not_in_raw_json():
    reset()
    data = b"\xff\xd8\xffPHOTO-A"
    item = manifest_row(data)
    result = lifecycle.archive_payload(payload(manifest=[item]), None, render_ok)
    assert result["ok"] and result["photo_uploads"]["pending"] == 1
    site_id = result["site_id"]
    conn = sqlite3.connect(DB_FILE)
    try:
        row = conn.execute(
            "SELECT queue_id,status,original_filename,client_sha256 FROM attachment_uploads"
        ).fetchone()
        assert row == (item["queue_id"], "pending", "wall.jpg", item["sha256"])
        raw = json.loads(conn.execute(
            "SELECT raw_json FROM sites WHERE site_id=?", (site_id,)).fetchone()[0])
        assert "attachment_manifest" not in raw
    finally:
        conn.close()
    listed = repository.search_pits(limit=10)["pits"][0]
    assert listed["pending_photos"] == 1


def test_upload_is_idempotent_by_queue_id():
    reset()
    data = b"\xff\xd8\xffPHOTO-B"
    item = manifest_row(data)
    archived = lifecycle.archive_payload(payload(manifest=[item]), None, render_ok)
    site_id = archived["site_id"]

    first, code = call_attach(site_id, item, data)
    assert code == 200 and first["ok"] and first["attachment_id"]
    second, code = call_attach(site_id, item, data)
    assert code == 200 and second["ok"] and second["idempotent"]
    assert second["attachment_id"] == first["attachment_id"]

    conn = sqlite3.connect(DB_FILE)
    try:
        assert conn.execute("SELECT COUNT(*) FROM attachments").fetchone()[0] == 1
        state = conn.execute(
            "SELECT status,attachment_id FROM attachment_uploads WHERE queue_id=?",
            (item["queue_id"],)).fetchone()
        assert state == ("stored", first["attachment_id"])
    finally:
        conn.close()


def test_unregistered_or_mismatched_upload_stays_unstored():
    reset()
    data = b"\xff\xd8\xffPHOTO-C"
    registered = manifest_row(data)
    archived = lifecycle.archive_payload(payload(manifest=[registered]), None, render_ok)
    site_id = archived["site_id"]

    other = dict(registered, queue_id=str(uuid.uuid4()))
    response, code = call_attach(site_id, other, data)
    assert code == 409 and response["expected"] is False

    response, code = call_attach(site_id, registered, data + b"changed")
    assert code == 409 and "size" in response["msg"].lower()
    conn = sqlite3.connect(DB_FILE)
    try:
        assert conn.execute("SELECT COUNT(*) FROM attachments").fetchone()[0] == 0
        assert conn.execute(
            "SELECT status FROM attachment_uploads WHERE queue_id=?",
            (registered["queue_id"],)).fetchone()[0] == "pending"
    finally:
        conn.close()


def test_byte_duplicate_satisfies_each_expected_queue_item():
    reset()
    data = b"\xff\xd8\xffPHOTO-D"
    one = manifest_row(data, filename="one.jpg")
    two = manifest_row(data, filename="two.jpg")
    archived = lifecycle.archive_payload(payload(manifest=[one, two]), None, render_ok)
    site_id = archived["site_id"]
    first, _ = call_attach(site_id, one, data)
    second, _ = call_attach(site_id, two, data)
    assert first["ok"] and second["ok"] and second["duplicate"]
    assert first["attachment_id"] == second["attachment_id"]
    conn = sqlite3.connect(DB_FILE)
    try:
        assert conn.execute("SELECT COUNT(*) FROM attachments").fetchone()[0] == 1
        states = conn.execute(
            "SELECT status,attachment_id FROM attachment_uploads ORDER BY queue_id"
        ).fetchall()
        assert states == [("stored", first["attachment_id"]),
                          ("stored", first["attachment_id"])]
    finally:
        conn.close()


def test_cancellation_is_explicit_and_stored_items_cannot_be_cancelled():
    reset()
    data = b"\xff\xd8\xffPHOTO-E"
    pending = manifest_row(data)
    archived = lifecycle.archive_payload(payload(manifest=[pending]), None, render_ok)
    site_id = archived["site_id"]
    cancelled = repository.cancel_attachment_upload(site_id, pending["queue_id"])
    assert cancelled["ok"] and cancelled["cancelled"]
    response, code = call_attach(site_id, pending, data)
    assert code == 409 and response["cancelled"]
    # Another tab still shows it, or the answer to its × got lost: Archive Changes
    # said "Photo queue_id … cannot be reused" and the pit was stuck.
    again = lifecycle.archive_payload(payload(manifest=[pending]), site_id, render_ok)
    assert again["ok"], again
    response, code = call_attach(site_id, pending, data)
    assert code == 409 and response["cancelled"], "it stays off"

    stored = manifest_row(data + b"2", filename="stored.jpg")
    lifecycle.archive_payload(payload(manifest=[stored]), site_id, render_ok)
    uploaded, _ = call_attach(site_id, stored, data + b"2")
    refused = repository.cancel_attachment_upload(site_id, stored["queue_id"])
    assert uploaded["ok"] and refused["ok"] is False and refused["stored"]


def test_manifest_enforces_category_and_sheet_limits_before_upload():
    reset()
    data = b"\xff\xd8\xffLIMIT"
    too_many = [manifest_row(data + bytes([i]), filename=f"p{i}.jpg") for i in range(7)]
    result = lifecycle.archive_payload(payload(manifest=too_many), None, render_ok)
    assert result["ok"] is False and "can have 6 pit wall photos" in result["msg"]
    conn = sqlite3.connect(DB_FILE)
    try:
        assert conn.execute("SELECT COUNT(*) FROM sites").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM attachment_uploads").fetchone()[0] == 0
    finally:
        conn.close()

    pdf = manifest_row(b"%PDF-1.4", category="sheet", filename="sheet.pdf")
    pdf["mime_type"] = "application/pdf"
    image = manifest_row(data, category="sheet", filename="sheet.jpg")
    result = lifecycle.archive_payload(payload(pid="MIX", manifest=[pdf, image]), None, render_ok)
    assert result["ok"] is False and "never a mix" in result["msg"]


def test_manifest_fields_of_the_wrong_kind_are_refused_not_a_crash():
    # Each of these raised inside the archive (AttributeError, TypeError, or a
    # UnicodeEncodeError storing the name) instead of being refused.
    reset()
    data = b"\xff\xd8\xffKIND"
    for field, value, text in (("category", 5, "invalid category"),
                               ("filename", ["a.jpg"], "valid filename")):
        row = manifest_row(data, filename="ok.jpg")
        row[field] = value
        result = lifecycle.archive_payload(payload(pid="KIND", manifest=[row]), None, render_ok)
        assert result["ok"] is False and text in result["msg"], (field, value, result)
    # The MIME type is advisory: one that is not plain text is dropped.
    row = manifest_row(data, filename="ok.jpg")
    row["mime_type"] = 7
    result = lifecycle.archive_payload(payload(pid="KINDMIME", manifest=[row]), None, render_ok)
    assert result["ok"], result


def test_an_odd_name_never_keeps_a_photograph_or_its_pit_out():
    # A line break in the name refused the whole pit, and a space at either end
    # was cut from the manifest but not from the upload: it never matched.
    reset()
    for i, (name, kept) in enumerate({
            "  spaced  .jpg": "spaced  .jpg", "wall.jpg ": "wall.jpg", "pit\n.jpg": "pit .jpg",
            "pit\x00.jpg": "pit .jpg", "pit\ud800.jpg": "pit .jpg", "": "photo", "\n": "photo",
            "a%22b.jpg": "a%22b.jpg", "Screenshot 9.41.07\u202fAM.png": "Screenshot 9.41.07\u202fAM.png",
            "L" * 300 + ".jpg": "L" * 255}.items()):
        data = b"\xff\xd8\xffODD" + bytes([i])
        row = manifest_row(data, filename=name)
        archived = lifecycle.archive_payload(payload(pid=f"ODD{i}", manifest=[row]), None, render_ok)
        assert archived["ok"], (name, archived)
        response, code = call_attach(archived["site_id"], dict(row, filename="as the browser writes it"), data)
        assert code == 200 and response["ok"], (name, response)
        conn = sqlite3.connect(DB_FILE)
        try:
            assert conn.execute("SELECT original_filename,status FROM attachment_uploads WHERE queue_id=?",
                                (row["queue_id"],)).fetchone() == (kept, "stored"), name
        finally:
            conn.close()


def test_manifest_file_cap_follows_configured_attachment_limit():
    # The manifest once kept a hardcoded 10 MB cap after the upload route
    # began honouring CRYOPIT_ATTACHMENT_MAX_MB: with the setting raised, a
    # 15 MB photo passed the browser and upload checks but refused Archive.
    # Config is read at import, so check in a process started with it set.
    script = """
import sys
from cryopit.repository import _attachment_manifest
row = {"queue_id": "00000000-0000-4000-8000-000000000001", "category": "pitwall",
       "filename": "wall.jpg", "size_bytes": int(sys.argv[1])}
try:
    _attachment_manifest({"attachment_manifest": [row]})
    print("accepted")
except ValueError as exc:
    print(exc)
"""
    env = {**os.environ, "CRYOPIT_ATTACHMENT_MAX_MB": "20", "CRYOPIT_MAX_BODY_MB": "32"}
    mb = 1024 * 1024
    out = {size: subprocess.run([sys.executable, "-c", script, str(size)], cwd=ROOT, env=env,
                                capture_output=True, text=True, check=True).stdout.strip()
           for size in (15 * mb, 20 * mb, 20 * mb + 1)}
    assert out[15 * mb] == "accepted", out
    assert out[20 * mb] == "accepted", out
    assert out[20 * mb + 1] == "Photo manifest row 1 exceeds the 20 MB limit.", out


def test_queue_id_cannot_be_reused_for_different_file_metadata():
    reset()
    data = b"\xff\xd8\xffPHOTO-G"
    item = manifest_row(data)
    first = lifecycle.archive_payload(payload(manifest=[item]), None, render_ok)
    changed = dict(item, filename="different.jpg", sha256=hashlib.sha256(data + b"x").hexdigest())
    result = lifecycle.archive_payload(payload(manifest=[changed]), first["site_id"], render_ok)
    assert result["ok"] is False and "changed filename" in result["msg"]
    conn = sqlite3.connect(DB_FILE)
    try:
        row = conn.execute(
            "SELECT original_filename,client_sha256,status FROM attachment_uploads WHERE queue_id=?",
            (item["queue_id"],)).fetchone()
        assert row == (item["filename"], item["sha256"], "pending")
    finally:
        conn.close()


def test_archive_without_a_manifest_is_refused():
    # The form always sends one, empty when nothing is queued. A request
    # without it says nothing about photographs, and nothing is guessed.
    reset()
    result = lifecycle.archive_payload(payload("NOMANIFEST"), None, render_ok)
    assert result == {"ok": False, "msg": "attachment_manifest must be a list "
                                          "(empty when no photographs are queued)."}, result
    assert repository.search_pits(limit=10)["pits"] == []
    assert not Path(EXPORTS_DIR).exists() or not any(
        "NOMANIFEST" in d.name for d in Path(EXPORTS_DIR).iterdir())


def test_interrupted_archive_keeps_expected_manifest_through_recovery():
    reset()
    data = b"\xff\xd8\xffPHOTO-RECOVERY"
    item = manifest_row(data)

    def render_fail(_payload):
        raise RuntimeError("fault injected while building archive")

    with patch.object(__import__("logging").getLogger(lifecycle.__name__), "exception") as expected_log:
        failed = lifecycle.archive_payload(payload(manifest=[item]), None, render_fail)
    expected_log.assert_called_once()
    assert failed["ok"] is False and failed["pending"]
    site_id = failed["site_id"]
    conn = sqlite3.connect(DB_FILE)
    try:
        assert conn.execute(
            "SELECT status FROM attachment_uploads WHERE queue_id=?",
            (item["queue_id"],)).fetchone() == ("pending",)
    finally:
        conn.close()

    recovered = lifecycle.recover_pending(site_id, render_ok)
    assert recovered["ok"] and recovered["photo_uploads"]["pending"] == 1
    listed = repository.search_pits(limit=10)["pits"]
    assert listed and listed[0]["site_id"] == site_id and listed[0]["pending_photos"] == 1


def test_rearchive_does_not_silently_cancel_absent_expectations():
    reset()
    data = b"\xff\xd8\xffPHOTO-F"
    item = manifest_row(data)
    first = lifecycle.archive_payload(payload(manifest=[item]), None, render_ok)
    second = lifecycle.archive_payload(payload(pid="PHOTO", manifest=[]), first["site_id"], render_ok)
    assert second["ok"] and second["photo_uploads"]["pending"] == 1
    assert repository.list_attachment_uploads(first["site_id"])[0]["queue_id"] == item["queue_id"]


if __name__ == "__main__":
    tests = sorted((name, fn) for name, fn in globals().items()
                   if name.startswith("test_") and callable(fn))
    for name, fn in tests:
        fn()
        print("PASS", name)
    print(f"{len(tests)} photo-manifest tests passed")
