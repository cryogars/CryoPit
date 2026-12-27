"""Recently Deleted (cryopit/trash.py), through the server as the form uses it.

A deleted pit leaves every live table and the archive folder at once, waits
whole in deleted_pits and exports/.deleted/<site_id>, and Restore puts back
exactly what was there: rows, revisions, photos. These tests also stop a
delete and a restore between their database and disk steps, as a crash
would, and check that the next start finishes them; and they hold the
refusals: an interrupted archive, a Pit ID or folder taken since, another
window archiving the deleted pit, a transfer import of it, a site ID that is
not one, and a server without edits.

Run:  python3 tests/test_trash.py
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="cryopit-trash-"))
DB_FILE = str(TMP / "cryopit.db")
EXPORTS = TMP / "exports"
os.environ.update({
    "CRYOPIT_DATA_DIR": str(TMP),
    "CRYOPIT_ENABLE_EDIT": "true",
    "CRYOPIT_TRUST_PROXY_AUTH": "false",
    "CRYOPIT_RATE_LIMIT_WRITES_PER_MINUTE": "10000",
    "CRYOPIT_RATE_LIMIT_UPLOADS_PER_MINUTE": "10000",
})

from cryopit import make_app, trash  # noqa: E402
import cryopit.web as web  # noqa: E402

web._render_figures = lambda payload: (b"\x89PNG\r\n\x1a\nTEST", b"%PDF-1.4\nTEST")
app = make_app()
client = app.test_client()
TOKEN = re.search(r"const CSRF_TOKEN = '([^']+)'",
                  client.get("/").get_data(as_text=True)).group(1)
HEADERS = {"X-CryoPit-CSRF": TOKEN}
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 64

_n = 0


def payload(pid, date="2026-02-10"):
    return {
        "meta": {"pit_id": pid, "location": "Grand Mesa, CO", "site": "Skyway", "campaign": "",
                 "date": date, "total_depth": 100, "recorded_by": "A", "surveyors": "B",
                 "latitude": 39.03, "longitude": -108.06,
                 "density_resolution_method": "interval_precedence"},
        "weather": {}, "ground": {},
        "temperature": [{"height": 100, "temp": -6}, {"height": 0, "temp": -1}],
        "density": [{"top": 100, "bottom": 0, "a": 300, "b": 310, "c": None}],
        "lwc": [], "ssa": [],
        "stratigraphy": [{"top": 100, "bottom": 0, "gtype": "RG", "hardness": "1F", "wetness": "D"}],
        "instruments": [{"name": "SMP", "sn": "S-1", "used": "Y"}],
        "ssa_calibration": {}, "attachment_manifest": [],
    }


def archive(p, site_id=None, revision_id=None):
    if site_id:
        p = {**p, "site_id": site_id, "base_revision_id": revision_id}
    return client.post("/api/archive", json=p, headers=HEADERS).get_json()


def new_pit(pid=None, date="2026-02-10"):
    global _n
    _n += 1
    pid = pid or f"TRASH{_n:02d}"
    r = archive(payload(pid, date))
    assert r["ok"], r
    return r


def test_a_form_whose_pit_was_deleted_makes_a_new_one():
    # The answer to its first archive got lost; the pit was seen on Home, and
    # deleted there. Its id stays with the deleted one, which can come back.
    p = {**payload("LOSTTHENDELETED"), "new_site_id": str(uuid.uuid4())}
    first = archive(p)
    assert first["ok"] and first["site_id"] == p["new_site_id"], first
    for step in ("delete", "delete for good"):
        path = f"/api/pit/{first['site_id']}/delete" if step == "delete" else f"/api/deleted/{first['site_id']}/delete"
        assert client.post(path, headers=HEADERS).status_code == 200, step
        made = archive(p)
        assert made["ok"] and made["site_id"] != first["site_id"], (step, made)
        for gone in (f"/api/pit/{made['site_id']}/delete", f"/api/deleted/{made['site_id']}/delete"):
            assert client.post(gone, headers=HEADERS).status_code == 200


def attach_photo(site_id, data=JPEG, name="wall.jpg"):
    qid = str(uuid.uuid4())
    conn = sqlite3.connect(DB_FILE)
    try:
        conn.execute(
            """INSERT INTO attachment_uploads(queue_id,site_id,category,original_filename,
               mime_type,size_bytes,client_sha256,status) VALUES (?,?,?,?,?,?,?,'pending')""",
            (qid, site_id, "pitwall", name, "image/jpeg", len(data), hashlib.sha256(data).hexdigest()))
        conn.commit()
    finally:
        conn.close()
    r = client.post(f"/api/attach/{site_id}", headers=HEADERS, content_type="multipart/form-data",
                    data={"category": "pitwall", "queue_id": qid, "file": (io.BytesIO(data), name)})
    assert r.status_code == 200, r.get_json()


def snapshot(site_id):
    """Every row the pit has, table by table, as trash.py keeps them."""
    conn = sqlite3.connect(DB_FILE)
    try:
        return json.dumps(trash._rows(conn, site_id), sort_keys=True)
    finally:
        conn.close()


def files(folder: Path):
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def post(path):
    r = client.post(path, json={}, headers=HEADERS)
    return r.status_code, r.get_json()


def listed():
    return [p["pit_id"] for p in client.get("/api/pits?offset=0").get_json()["pits"]]


def trashed():
    return client.get("/api/deleted").get_json()["pits"]


def test_delete_takes_the_pit_out_of_everything_and_restore_puts_it_back_whole():
    first = new_pit("WHOLE01")
    sid = first["site_id"]
    edited = payload("WHOLE01"); edited["meta"]["recorded_by"] = "A. Marshall"
    second = archive(edited, sid, first["revision_id"])
    assert second["ok"] and second["revision_id"] != first["revision_id"], second
    attach_photo(sid)
    folder = Path(second["folder"])
    rows_before, files_before = snapshot(sid), files(folder)
    assert any(k.endswith(".jpg") for k in files_before), "the photo is in the folder"

    code, r = post(f"/api/pit/{sid}/delete")
    assert code == 200 and r == {"ok": True, "pit_id": "WHOLE01", "keep_days": 30}, r
    assert "WHOLE01" not in listed()
    assert not folder.exists() and (EXPORTS / ".deleted" / sid).is_dir()
    assert json.loads(snapshot(sid)) == {t: [] for t in trash.PIT_TABLES}, "no live row is left"
    load = client.get(f"/api/load/{sid}").get_json()
    assert load["ok"] is False and "WHOLE01 was deleted. Restore it from Recently Deleted" in load["msg"]
    assert client.get("/api/workspace").get_json()["deleted"] == 1
    [item] = trashed()
    assert item["pit_id"] == "WHOLE01" and item["days_left"] == 30 and item["site"] == "Skyway"

    code, r = post(f"/api/deleted/{sid}/restore")
    assert code == 200 and r == {"ok": True, "pit_id": "WHOLE01"}, r
    assert snapshot(sid) == rows_before, "every row comes back as it was"
    assert files(folder) == files_before, "the folder comes back byte for byte"
    assert not (EXPORTS / ".deleted" / sid).exists() and trashed() == []
    assert "WHOLE01" in listed()
    # and it is an ordinary pit again: it opens and takes changes
    load = client.get(f"/api/load/{sid}").get_json()
    assert load["ok"] and load["revision_id"] == second["revision_id"]
    again = payload("WHOLE01"); again["meta"]["recorded_by"] = "Ann"
    third = archive(again, sid, load["revision_id"])
    assert third["ok"] and third["updated"], third


def test_delete_now_removes_it_for_good():
    r = new_pit()
    sid, folder = r["site_id"], Path(r["folder"])
    assert post(f"/api/pit/{sid}/delete")[0] == 200
    code, out = post(f"/api/deleted/{sid}/delete")
    assert code == 200 and out == {"ok": True}, out
    assert not (EXPORTS / ".deleted" / sid).exists() and not folder.exists()
    assert sid not in [p["site_id"] for p in trashed()]
    code, out = post(f"/api/deleted/{sid}/restore")
    assert code == 404 and "no longer in Recently Deleted" in out["msg"]


def test_what_is_done_already_is_no_error():
    """A browser that got no answer asks again, by itself. "It may have been deleted
    already" was all it said then, with the deleted pit still open."""
    r = new_pit()
    sid, pid = r["site_id"], r["pit_id"]
    for path, answer in ((f"/api/pit/{sid}/delete", {"pit_id": pid, "keep_days": 30}),
                         (f"/api/deleted/{sid}/restore", {"pit_id": pid})):
        assert post(path) == post(path) == (200, {"ok": True, **answer}), path
    assert sid in [p["site_id"] for p in client.get("/api/pits?offset=0").get_json()["pits"]]
    post(f"/api/pit/{sid}/delete")
    assert post(f"/api/deleted/{sid}/delete") == post(f"/api/deleted/{sid}/delete") == (200, {"ok": True})
    assert post(f"/api/deleted/{sid}/restore")[0] == post(f"/api/pit/{sid}/delete")[0] == 404


def test_pits_older_than_30_days_are_removed():
    r = new_pit()
    sid = r["site_id"]
    post(f"/api/pit/{sid}/delete")
    conn = sqlite3.connect(DB_FILE)
    conn.execute("UPDATE deleted_pits SET deleted_at=datetime('now','-29 days','-23 hours') WHERE site_id=?", (sid,))
    conn.commit(); conn.close()
    assert [p["days_left"] for p in trashed() if p["site_id"] == sid] == [1], "the last day reads 1 day"
    conn = sqlite3.connect(DB_FILE)
    conn.execute("UPDATE deleted_pits SET deleted_at=datetime('now','-30 days','-1 minute') WHERE site_id=?", (sid,))
    conn.commit(); conn.close()
    assert sid not in [p["site_id"] for p in trashed()]
    assert not (EXPORTS / ".deleted" / sid).exists()


def test_a_crash_between_the_database_and_the_disk_is_finished_at_the_next_start():
    r = new_pit()
    sid, folder = r["site_id"], Path(r["folder"])
    real = trash.settle
    trash.settle = lambda site_id: None          # the process dies after the commit
    try:
        assert post(f"/api/pit/{sid}/delete")[0] == 200
        assert folder.is_dir(), "the folder has not moved yet"
        trash.settle = real
        trash.settle_all()                       # the next start
        assert not folder.exists() and (EXPORTS / ".deleted" / sid).is_dir()

        trash.settle = lambda site_id: None
        assert post(f"/api/deleted/{sid}/restore")[0] == 200
        assert not folder.exists(), "restored in the database, folder still in .deleted"
        trash.settle = real
        trash.settle_all()
        assert folder.is_dir() and not (EXPORTS / ".deleted" / sid).exists()

        post(f"/api/pit/{sid}/delete")
        trash.settle = lambda site_id: None
        assert post(f"/api/deleted/{sid}/delete")[0] == 200
        assert (EXPORTS / ".deleted" / sid).is_dir()
        trash.settle = real
        trash.settle_all()
        assert not (EXPORTS / ".deleted" / sid).exists()
    finally:
        trash.settle = real
    # a folder at the pit's place that does not name the pit is not moved
    r = new_pit()
    sid, folder = r["site_id"], Path(r["folder"])
    trash.settle = lambda site_id: None
    try:
        post(f"/api/pit/{sid}/delete")
    finally:
        trash.settle = real
    (folder / ".cryopit-archive.json").write_text(json.dumps({"site_id": str(uuid.uuid4())}))
    trash.settle_all()
    assert folder.is_dir() and not (EXPORTS / ".deleted" / sid).exists()
    post(f"/api/deleted/{sid}/delete"); shutil.rmtree(folder)
    # a folder in .deleted that is not CryoPit's is left alone
    stray = EXPORTS / ".deleted" / "notes"
    stray.mkdir(parents=True)
    trash.settle_all()
    assert stray.is_dir()


def test_restore_refuses_when_its_pit_id_or_folder_was_taken_since():
    r = new_pit("TAKEN01")
    sid = r["site_id"]
    post(f"/api/pit/{sid}/delete")
    other = new_pit("TAKEN01")                    # the Pit ID is free while it is deleted
    code, out = post(f"/api/deleted/{sid}/restore")
    assert code == 409 and "A pit named TAKEN01 was archived since" in out["msg"], out
    # renamed: now it is the folder on disk that stands in the way
    renamed = payload("TAKEN02")
    assert archive(renamed, other["site_id"], other["revision_id"])["ok"]
    (EXPORTS / Path(r["folder"]).name).mkdir()
    code, out = post(f"/api/deleted/{sid}/restore")
    assert code == 409 and "is in the exports folder now" in out["msg"], out
    (EXPORTS / Path(r["folder"]).name).rmdir()
    code, out = post(f"/api/deleted/{sid}/restore")
    assert code == 200, out


def test_a_pit_whose_folder_was_moved_away_is_restored_all_the_same():
    """Its record is in the database. Restore refused it for good."""
    r = new_pit("MOVED01"); sid = r["site_id"]
    attach_photo(sid)
    shutil.rmtree(r["folder"])
    assert post(f"/api/pit/{sid}/delete")[0] == 200
    code, out = post(f"/api/deleted/{sid}/restore")
    assert code == 200, out
    [photo] = client.get(f"/api/attachments/{sid}").get_json()["attachments"]
    assert photo["storage_status"] == "missing"
    again = client.get(f"/api/load/{sid}").get_json()
    again["pit"]["attachment_manifest"] = []
    assert archive(again["pit"], sid, again["revision_id"])["ok"] and Path(r["folder"], "csv").is_dir()


def test_what_cannot_be_deleted():
    r = new_pit()
    sid = r["site_id"]
    conn = sqlite3.connect(DB_FILE)
    conn.execute("UPDATE sites SET pending_export_folder=export_folder WHERE site_id=?", (sid,))
    conn.commit(); conn.close()
    code, out = post(f"/api/pit/{sid}/delete")
    assert code == 409 and "last archive was interrupted" in out["msg"], out
    conn = sqlite3.connect(DB_FILE)
    conn.execute("UPDATE sites SET pending_export_folder=NULL WHERE site_id=?", (sid,))
    conn.commit(); conn.close()
    # a site ID is checked before it names any folder
    before = sorted(p.name for p in EXPORTS.iterdir())
    for bad in ("..", "not-a-uuid", sid.upper(), "%2e%2e"):
        for path in (f"/api/pit/{bad}/delete", f"/api/deleted/{bad}/restore", f"/api/deleted/{bad}/delete"):
            code, out = post(path)
            assert code in (404, 405) and not (out or {}).get("ok"), (path, code, out)
    assert sorted(p.name for p in EXPORTS.iterdir()) == before
    code, out = post(f"/api/pit/{uuid.uuid4()}/delete")
    assert code == 404 and "not in the database" in out["msg"]
    # like every change, a delete needs the page's CSRF token
    r = client.post(f"/api/pit/{sid}/delete", json={})
    assert r.status_code == 403 and r.get_json()["error"] == "csrf_invalid"
    assert sid in [p["site_id"] for p in client.get("/api/pits?offset=0").get_json()["pits"]]


def test_another_window_cannot_archive_or_attach_to_a_deleted_pit():
    r = new_pit("WINDOW01")
    sid = r["site_id"]
    post(f"/api/pit/{sid}/delete")
    out = archive(payload("WINDOW01"), sid, r["revision_id"])
    assert out["ok"] is False and "WINDOW01 was deleted" in out["msg"], out
    assert sid in [p["site_id"] for p in trashed()] and "WINDOW01" not in listed(), "nothing was created"
    up = client.post(f"/api/attach/{sid}", headers=HEADERS, content_type="multipart/form-data",
                     data={"category": "pitwall", "queue_id": str(uuid.uuid4()),
                           "file": (io.BytesIO(JPEG), "late.jpg")})
    assert up.status_code == 404 and "WINDOW01 was deleted" in up.get_json()["msg"]
    post(f"/api/deleted/{sid}/delete")


def test_a_transfer_import_does_not_bring_back_a_deleted_pit_beside_it():
    from cryopit import transfer
    r = new_pit("CARRY01")
    sid = r["site_id"]
    b1, b2 = TMP / "carry-1.zip", TMP / "carry-2.zip"
    transfer.create_transfer(b1, sid, db_path=DB_FILE, export_dir=EXPORTS)
    transfer.create_transfer(b2, sid, db_path=DB_FILE, export_dir=EXPORTS)
    post(f"/api/pit/{sid}/delete")
    report = transfer.import_transfer(b1, destination_owner="local", db_path=DB_FILE, export_dir=EXPORTS)
    [item] = report["items"]
    assert item["result"] == "conflict" and "CARRY01 is in Recently Deleted here" in item["message"], item
    assert "CARRY01" not in listed()
    assert post(f"/api/deleted/{sid}/restore")[0] == 200, "and Restore still works"
    post(f"/api/pit/{sid}/delete"); post(f"/api/deleted/{sid}/delete")
    report = transfer.import_transfer(b2, destination_owner="local", db_path=DB_FILE, export_dir=EXPORTS)
    assert report["summary"] == {"imported": 1}, report["summary"]
    assert "CARRY01" in listed()


def test_each_owner_sees_and_restores_only_their_own():
    r = new_pit()
    sid = r["site_id"]
    post(f"/api/pit/{sid}/delete")
    real = trash.current_user
    trash.current_user = lambda: "someone-else"
    try:
        assert trash.list_trash() == [] and trash.count_trash() == 0
        for fn in (trash.restore, trash.delete_now):
            try:
                fn(sid)
                raise AssertionError(f"{fn.__name__} worked for another owner")
            except trash.TrashError as exc:
                assert exc.status == 404
    finally:
        trash.current_user = real
    assert post(f"/api/deleted/{sid}/delete")[0] == 200


def test_a_server_without_edits_does_not_delete():
    r = new_pit()
    sid = r["site_id"]
    web.ENABLE_EDIT = False
    try:
        code, out = post(f"/api/pit/{sid}/delete")
        assert code == 403 and "turned off" in out["msg"]
        assert client.get("/api/deleted").get_json() == {"pits": []}
        assert client.get("/api/workspace").get_json()["deleted"] == 0
        for path in (f"/api/deleted/{sid}/restore", f"/api/deleted/{sid}/delete"):
            assert post(path)[0] == 403
    finally:
        web.ENABLE_EDIT = True
    assert r["pit_id"] in listed()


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
