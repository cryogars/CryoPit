"""Attachment filesystem/SQLite compensation and recovery tests."""
from __future__ import annotations

import hashlib
import io
import importlib
import os
import shutil
import sqlite3
import sys
import tempfile
import types
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="cryopit-attachments-"))
os.environ["CRYOPIT_DATA_DIR"] = str(TMP)
DB_FILE = str(TMP / "cryopit.db")
EXPORTS_DIR = str(TMP / "exports")

PKG = "_cryopit_attachments_test"
pkg = types.ModuleType(PKG)
pkg.__path__ = [str(ROOT / "cryopit")]
pkg.__version__ = "test"   # what the package root gives its modules
sys.modules[PKG] = pkg


class _Blueprint:
    def __init__(self, *_a, **_k): pass
    @staticmethod
    def _decorator(*_a, **_k): return lambda fn: fn
    get = post = before_app_request = after_request = _decorator


request = types.SimpleNamespace(form={}, files={}, headers={}, path="", method="POST",
                                get_json=lambda silent=True: None)
flask_stub = types.ModuleType("flask")
flask_stub.Blueprint = _Blueprint
flask_stub.Response = lambda body=None, **kwargs: (body, kwargs)
flask_stub.abort = lambda code, description=None: (_ for _ in ()).throw(RuntimeError(code))
flask_stub.jsonify = lambda obj=None, **kwargs: obj if obj is not None else kwargs
flask_stub.request = request
flask_stub.send_file = lambda path, **kwargs: (path, kwargs)
flask_stub.has_request_context = lambda: False
sys.modules["flask"] = flask_stub

config = importlib.import_module(f"{PKG}.config")
db = importlib.import_module(f"{PKG}.db")
repository = importlib.import_module(f"{PKG}.repository")
lifecycle = importlib.import_module(f"{PKG}.archive_lifecycle")
storage = importlib.import_module(f"{PKG}.attachment_storage")
stage_upload_stream = importlib.import_module(f"{PKG}.upload_staging").stage_upload_stream
copy_name = importlib.import_module(f"{PKG}.storage_lifecycle").copy_name
web = importlib.import_module(f"{PKG}.web")
send = importlib.import_module(f"{PKG}.send")


class Upload:
    def __init__(self, data, filename):
        self.data, self.filename = data, filename
        self.stream = io.BytesIO(data)
    def read(self, size=-1):
        return self.stream.read(size)


class FaultConn:
    def __init__(self, real, match): self.real, self.match, self.fired = real, match, False
    def execute(self, sql, *args):
        if not self.fired and self.match in " ".join(sql.split()):
            self.fired = True
            raise sqlite3.OperationalError("fault injected")
        return self.real.execute(sql, *args)
    def __getattr__(self, name): return getattr(self.real, name)


def reset():
    for p in (Path(DB_FILE), Path(EXPORTS_DIR)):
        if p.is_dir(): shutil.rmtree(p)
        elif p.exists(): p.unlink()
    db.init_db()


def payload(pid="S9", manifest=None):
    p = {"meta": {"pit_id": pid, "campaign": "WY2026", "date": "2026-02-10",
                  "location": "Grand Mesa", "site": "Ridge", "total_depth": 100,
                  "recorded_by": "A", "surveyors": "B", "no_instruments": False,
                  "no_tasks": False, "density_resolution_method": "interval_precedence"},
         "weather": {}, "ground": {}, "temperature": [], "density": [], "lwc": [],
         "stratigraphy": [], "ssa": [], "ssa_calibration": {}, "instruments": []}
    if manifest is not None: p["attachment_manifest"] = manifest
    return p


def render_ok(_payload): return b"\x89PNG\r\n\x1a\nTEST", b"%PDF-1.4\nTEST"


def manifest(data, category="pitwall", filename="wall.jpg", top=None, bottom=None):
    return {"queue_id": str(uuid.uuid4()), "category": category, "filename": filename,
            "mime_type": "image/jpeg", "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "top_cm": top, "bottom_cm": bottom}


def archive_one(data=b"\xff\xd8\xffCONSISTENCY", item=None):
    item = item or manifest(data)
    result = lifecycle.archive_payload(payload(manifest=[item]), None, render_ok)
    assert result["ok"]
    return result["site_id"], item


def call_attach(site_id, item, data):
    request.form = {"category": item["category"], "queue_id": item["queue_id"]}
    if item.get("top_cm") is not None: request.form["top_cm"] = str(item["top_cm"])
    if item.get("bottom_cm") is not None: request.form["bottom_cm"] = str(item["bottom_cm"])
    request.files = {"file": Upload(data, item["filename"])}
    result = web.api_attach(site_id)
    return result if isinstance(result, tuple) else (result, 200)


def site_folder(site_id):
    conn = sqlite3.connect(DB_FILE)
    try: folder = conn.execute("SELECT export_folder FROM sites WHERE site_id=?", (site_id,)).fetchone()[0]
    finally: conn.close()
    return Path(EXPORTS_DIR) / folder


def prepare_staged(site_id, item, data, filename="reserved.jpg"):
    digest = hashlib.sha256(data).hexdigest()
    rel = storage.target_relpath(item["category"], item.get("top_cm"), item.get("bottom_cm"), filename)
    conn = sqlite3.connect(DB_FILE)
    try:
        folder = conn.execute("SELECT export_folder FROM sites WHERE site_id=?", (site_id,)).fetchone()[0]
        conn.execute("""UPDATE attachment_uploads SET publication_state='reserved',
                        target_relpath=?,server_sha256=? WHERE queue_id=?""",
                     (rel, digest, item["queue_id"]))
        conn.commit()
    finally: conn.close()
    inbound = stage_upload_stream(io.BytesIO(data), max_bytes=len(data) + 1)
    staged = storage.adopt_staged_file(folder, item["queue_id"], inbound.path)
    conn = sqlite3.connect(DB_FILE)
    try:
        conn.execute("UPDATE attachment_uploads SET publication_state='staged',staged_relpath=? WHERE queue_id=?",
                     (staged, item["queue_id"]))
        conn.commit()
    finally: conn.close()
    return folder, staged, rel


def test_active_reservation_is_not_reset_by_concurrent_reconciliation():
    reset(); data = b"\xff\xd8\xffACTIVE"; site_id, item = archive_one(data)
    conn = sqlite3.connect(DB_FILE)
    try:
        conn.execute("UPDATE attachment_uploads SET publication_state='reserved',target_relpath='uploads/pitwall/x.jpg',server_sha256=? WHERE queue_id=?",
                     (hashlib.sha256(data).hexdigest(), item["queue_id"]))
        conn.commit()
    finally: conn.close()
    result = storage.recover_upload(item["queue_id"], "local")
    assert result["in_progress"]
    conn = sqlite3.connect(DB_FILE)
    try: assert conn.execute("SELECT publication_state FROM attachment_uploads").fetchone() == ("reserved",)
    finally: conn.close()


def test_stale_reservation_is_released_for_browser_retry():
    reset(); data = b"\xff\xd8\xffSTALE"; site_id, item = archive_one(data)
    conn = sqlite3.connect(DB_FILE)
    try:
        conn.execute("UPDATE attachment_uploads SET publication_state='reserved',target_relpath='uploads/pitwall/x.jpg',server_sha256=?,updated_at=datetime('now','-10 minutes') WHERE queue_id=?",
                     (hashlib.sha256(data).hexdigest(), item["queue_id"]))
        conn.commit()
    finally: conn.close()
    result = storage.recover_upload(item["queue_id"], "local")
    assert result["retry"]
    conn = sqlite3.connect(DB_FILE)
    try: assert conn.execute("SELECT publication_state,target_relpath FROM attachment_uploads").fetchone() == (None, None)
    finally: conn.close()


def test_a_start_clears_what_a_crash_left_of_an_upload():
    """Killed while a photo was arriving, CryoPit held it as arriving for five
    minutes more, and left its half file in the pit's folder for good, which
    refused every transfer."""
    reset(); data = b"\xff\xd8\xffCRASH"; site_id, item = archive_one(data)
    half = site_folder(site_id) / storage.stage_relpath(item["queue_id"])
    half.parent.mkdir(); half.write_bytes(data[:4])
    conn = sqlite3.connect(DB_FILE)
    try:
        conn.execute("UPDATE attachment_uploads SET publication_state='reserved',target_relpath='uploads/pitwall/x.jpg',server_sha256=?,updated_at=datetime('now') WHERE queue_id=?",
                     (hashlib.sha256(data).hexdigest(), item["queue_id"]))
        conn.commit()
    finally: conn.close()
    # while CryoPit runs, that is an upload in progress: left alone
    storage.reconcile_all()
    assert storage.recover_upload(item["queue_id"], "local").get("in_progress") and half.is_file()
    storage.reconcile_all(none_arriving=True)
    assert not half.exists()
    response, code = call_attach(site_id, item, data)      # and the browser's copy goes in at once
    assert code == 200 and response["ok"], response


def test_a_start_clears_what_a_power_cut_left_of_an_import():
    reset(); data = b"\xff\xd8\xffWHOLE"; site_id, item = archive_one(data)
    assert call_attach(site_id, item, data)[1] == 200
    whole = next((site_folder(site_id) / "uploads").rglob("*.jpg"))
    half = copy_name(whole); half.write_bytes(data[:4])
    record = copy_name(site_folder(site_id) / ".cryopit-archive.json"); record.write_bytes(b"{")
    staged = Path(EXPORTS_DIR) / storage.IMPORT_STAGING / str(uuid.uuid4()) / site_id / "uploads/pitwall/a.jpg"
    staged.parent.mkdir(parents=True); staged.write_bytes(data)
    storage.reconcile_all()                 # while CryoPit runs, one can be at work
    assert half.exists() and staged.exists()
    conn = sqlite3.connect(DB_FILE)
    try:
        conn.execute("UPDATE sites SET pending_export_folder=export_folder"); conn.commit()
        storage.reconcile_all(none_arriving=True)
        assert staged.exists(), "a pit that waits on Home still needs it"
        conn.execute("UPDATE sites SET pending_export_folder=NULL"); conn.commit()
    finally: conn.close()
    storage.reconcile_all(none_arriving=True)
    assert not half.exists() and not record.exists() and not staged.parents[3].exists() and whole.read_bytes() == data


def test_a_start_keeps_a_photo_that_had_fully_arrived():
    reset(); data = b"\xff\xd8\xffWHOLE"; site_id, item = archive_one(data)
    rel = storage.stage_relpath(item["queue_id"]); whole = site_folder(site_id) / rel
    whole.parent.mkdir(); whole.write_bytes(data)
    conn = sqlite3.connect(DB_FILE)
    try:
        conn.execute("UPDATE attachment_uploads SET publication_state='staged',staged_relpath=?,target_relpath='uploads/pitwall/whole.jpg',server_sha256=? WHERE queue_id=?",
                     (rel, hashlib.sha256(data).hexdigest(), item["queue_id"]))
        conn.commit()
    finally: conn.close()
    storage.reconcile_all(none_arriving=True)
    assert (site_folder(site_id) / "uploads/pitwall/whole.jpg").read_bytes() == data


def test_schema_has_recovery_journal_columns():
    reset()
    conn = sqlite3.connect(DB_FILE)
    try:
        ac = {r[1] for r in conn.execute("PRAGMA table_info(attachments)")}
        uc = {r[1] for r in conn.execute("PRAGMA table_info(attachment_uploads)")}
        assert {"storage_status", "storage_error", "pending_delete", "trash_relpath"} <= ac
        assert {"publication_state", "staged_relpath", "target_relpath", "server_sha256"} <= uc
    finally: conn.close()


def test_normal_upload_publishes_and_clears_journal():
    reset(); data = b"\xff\xd8\xffNORMAL"; site_id, item = archive_one(data)
    response, code = call_attach(site_id, item, data)
    assert code == 200 and response["ok"]
    conn = sqlite3.connect(DB_FILE)
    try:
        row = conn.execute("SELECT status,publication_state,staged_relpath,target_relpath FROM attachment_uploads").fetchone()
        att = conn.execute("SELECT filename,storage_status FROM attachments").fetchone()
        assert row == ("stored", None, None, None) and att[1] == "stored"
        assert (site_folder(site_id) / "uploads" / "pitwall" / att[0]).is_file()
        assert not list((site_folder(site_id) / ".attachment-staging").glob("*.part"))
        inbound = Path(EXPORTS_DIR) / ".upload-staging"
        assert not inbound.exists() or not list(inbound.glob("*.upload.part"))
    finally: conn.close()



def test_rejected_manifest_mismatch_removes_inbound_upload_scratch():
    reset(); data = b"\xff\xd8\xffMISMATCH"; site_id, item = archive_one(data)
    wrong = dict(item); wrong["category"] = "sheet"
    response, code = call_attach(site_id, wrong, data)
    assert code == 409 and not response["ok"]
    scratch = Path(EXPORTS_DIR) / ".upload-staging"
    assert not scratch.exists() or not list(scratch.glob("*.upload.part"))

def test_crash_after_publish_before_db_commit_recovers():
    reset(); data = b"\xff\xd8\xffCRASH"; site_id, item = archive_one(data)
    folder, staged_rel, target_rel = prepare_staged(site_id, item, data)
    stage = Path(EXPORTS_DIR) / folder / staged_rel
    target = Path(EXPORTS_DIR) / folder / target_rel
    target.parent.mkdir(parents=True, exist_ok=True); os.replace(stage, target)
    result = storage.recover_upload(item["queue_id"], "local")
    assert result["stored"] and target.is_file()
    conn = sqlite3.connect(DB_FILE)
    try: assert conn.execute("SELECT status FROM attachment_uploads").fetchone() == ("stored",)
    finally: conn.close()


def test_db_failure_after_publish_moves_file_back_to_stage():
    reset(); data = b"\xff\xd8\xffDBFAIL"; site_id, item = archive_one(data)
    folder, staged_rel, target_rel = prepare_staged(site_id, item, data)
    original_get_conn = storage.get_conn
    storage.get_conn = lambda: FaultConn(original_get_conn(), "INSERT OR IGNORE INTO attachments")
    try:
        try: storage.recover_upload(item["queue_id"], "local")
        except sqlite3.OperationalError: pass
        else: raise AssertionError("fault did not fire")
    finally: storage.get_conn = original_get_conn
    root = Path(EXPORTS_DIR) / folder
    assert (root / staged_rel).is_file() and not (root / target_rel).exists()
    conn = sqlite3.connect(DB_FILE)
    try:
        assert conn.execute("SELECT COUNT(*) FROM attachments").fetchone()[0] == 0
        assert conn.execute("SELECT publication_state FROM attachment_uploads").fetchone() == ("staged",)
    finally: conn.close()
    assert storage.recover_upload(item["queue_id"], "local")["stored"]


def test_missing_file_can_be_repaired_with_same_queue_id():
    reset(); data = b"\xff\xd8\xffREPAIR"; site_id, item = archive_one(data)
    response, _ = call_attach(site_id, item, data)
    root = site_folder(site_id)
    (root / "uploads" / "pitwall" / response["filename"]).unlink()
    storage.reconcile_site(site_id, "local", full=True)
    repaired, code = call_attach(site_id, item, data)
    assert code == 200 and repaired["ok"] and not repaired.get("duplicate")
    conn = sqlite3.connect(DB_FILE)
    try:
        assert conn.execute("SELECT storage_status FROM attachments").fetchone() == ("stored",)
        assert conn.execute("SELECT status FROM attachment_uploads").fetchone() == ("stored",)
    finally: conn.close()
    assert (root / "uploads" / "pitwall" / repaired["filename"]).is_file()


def test_reconciliation_quarantines_orphans_and_marks_missing():
    reset(); data = b"\xff\xd8\xffSCAN"; site_id, item = archive_one(data)
    response, _ = call_attach(site_id, item, data)
    root = site_folder(site_id)
    orphan = root / "uploads" / "pitwall" / "manual-orphan.jpg"
    orphan.write_bytes(b"orphan")
    stored = root / "uploads" / "pitwall" / response["filename"]
    stored.unlink()
    report = storage.reconcile_site(site_id, "local", full=True, stale_seconds=0)
    assert report["missing"] and "uploads/pitwall/manual-orphan.jpg" in report["quarantined"]
    assert not orphan.exists()
    assert list((root / ".attachment-orphans").rglob("manual-orphan.jpg"))
    conn = sqlite3.connect(DB_FILE)
    try: assert conn.execute("SELECT storage_status FROM attachments").fetchone() == ("missing",)
    finally: conn.close()
    [told] = send.overview("local")
    assert told["site_id"] == site_id and told["photos"] == 0, "it does not go along with a copy"


def test_a_photo_file_moved_away_is_noticed_and_so_is_its_return():
    """Opening the pit looks for its files. Nothing did, so a photo deleted in
    Finder was a grey square, and Home had no word for it."""
    reset(); data = b"\xff\xd8\xffAWAY"; site_id, item = archive_one(data)
    response, _ = call_attach(site_id, item, data)
    path = site_folder(site_id) / "uploads" / "pitwall" / response["filename"]
    by_hand = path.with_name("by-hand.jpg"); by_hand.write_bytes(b"mine")
    def states():
        assert storage.reconcile_site(site_id, "local", full=False)["ok"]
        conn = sqlite3.connect(DB_FILE)
        try: return conn.execute("SELECT a.storage_status,u.status FROM attachments a JOIN attachment_uploads u USING (attachment_id)").fetchone()
        finally: conn.close()
    away = Path(DB_FILE).parent / "on the desktop.jpg"
    path.rename(away)
    assert states() == ("missing", "stored"), "gone, and not 'in another browser'"
    away.rename(path)
    assert states() == ("stored", "stored") and by_hand.exists()
    path.rename(path.with_name("a better name.jpg"))        # still with the pit: it gets its place back
    assert states() == ("stored", "stored") and path.exists() and by_hand.exists()


def test_reconciliation_removes_only_unreferenced_stale_temp_files():
    reset(); site_id, _ = archive_one()
    root = site_folder(site_id); stage = root / ".attachment-staging"; stage.mkdir()
    stale = stage / "abandoned.part"; stale.write_bytes(b"x"); os.utime(stale, (1, 1))
    report = storage.reconcile_site(site_id, "local", full=True, stale_seconds=0)
    assert not stale.exists() and ".attachment-staging/abandoned.part" in report["removed_temps"]


def test_safe_delete_cancels_manifest_and_removes_file():
    reset(); data = b"\xff\xd8\xffDELETE"; site_id, item = archive_one(data)
    response, _ = call_attach(site_id, item, data)
    result = storage.begin_delete(site_id, response["attachment_id"], "local")
    assert result["deleted"]
    conn = sqlite3.connect(DB_FILE)
    try:
        assert conn.execute("SELECT COUNT(*) FROM attachments").fetchone()[0] == 0
        assert conn.execute("SELECT status,attachment_id FROM attachment_uploads").fetchone() == ("cancelled", None)
    finally: conn.close()
    assert not list((site_folder(site_id) / "uploads").rglob(response["filename"]))


def test_delete_db_failure_leaves_recoverable_trash():
    reset(); data = b"\xff\xd8\xffDELFAIL"; site_id, item = archive_one(data)
    response, _ = call_attach(site_id, item, data)
    original_get_conn = storage.get_conn
    storage.get_conn = lambda: FaultConn(original_get_conn(), "DELETE FROM attachments")
    try:
        try: storage.begin_delete(site_id, response["attachment_id"], "local")
        except sqlite3.OperationalError: pass
        else: raise AssertionError("delete fault did not fire")
    finally: storage.get_conn = original_get_conn
    root = site_folder(site_id)
    conn = sqlite3.connect(DB_FILE)
    try:
        pending, trash_rel = conn.execute("SELECT pending_delete,trash_relpath FROM attachments").fetchone()
        assert pending == 1 and (root / trash_rel).is_file()
    finally: conn.close()
    result = storage.recover_delete(site_id, response["attachment_id"], "local")
    assert result["deleted"] and not (root / trash_rel).exists()


def test_an_upload_is_never_written_over_another_file():
    """Names that differ only in capitals are one file on most disks of a Mac or
    a PC, and a file that was put there by hand is someone's too."""
    reset(); first, second, third = (b"\xff\xd8\xff" + word for word in (b"FIRST", b"SECOND", b"THIRD"))
    site_id, item = archive_one(first)
    response, code = call_attach(site_id, item, first)
    assert code == 200
    [there] = (site_folder(site_id) / "uploads" / "pitwall").iterdir()
    lower = there.with_name(there.name.replace("S9", "s9"))
    assert lower.name != there.name
    there.rename(lower)     # as it is called when the pit was s9 then
    conn = sqlite3.connect(DB_FILE)
    try: conn.execute("UPDATE attachments SET filename=?", (lower.name,)); conn.commit()
    finally: conn.close()
    by_hand = there.with_name(there.name.replace("_01", "_02"))
    by_hand.write_bytes(b"put here in Finder")
    for data in (second, third):
        item = manifest(data)
        assert lifecycle.archive_payload(payload(manifest=[item]), site_id, render_ok)["ok"]
        response, code = call_attach(site_id, item, data)
        assert code == 200, response
    conn = sqlite3.connect(DB_FILE)
    try: said = dict(conn.execute("SELECT filename,sha256 FROM attachments"))
    finally: conn.close()
    assert len(said) == len({name.lower() for name in said}) == 3, said
    for name, digest in said.items():
        assert hashlib.sha256((there.parent / name).read_bytes()).hexdigest() == digest, name
    assert by_hand.read_bytes() == b"put here in Finder"


def test_delete_enforces_owner():
    reset(); data = b"\xff\xd8\xffOWNER"; site_id, item = archive_one(data)
    response, _ = call_attach(site_id, item, data)
    assert storage.begin_delete(site_id, response["attachment_id"], "someone-else")["missing"]
    # a browser that got no answer asks again
    assert all(storage.begin_delete(site_id, response["attachment_id"], "local")["ok"] for _ in range(2))
    assert storage.begin_delete(site_id, response["attachment_id"], "someone-else")["missing"]


if __name__ == "__main__":
    tests = sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f))
    for name, fn in tests:
        fn(); print("PASS", name)
    print(f"{len(tests)} attachment-consistency tests passed")
