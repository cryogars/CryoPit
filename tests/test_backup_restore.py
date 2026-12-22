"""Backup, verify, and restore tests."""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cryopit.ops import (BackupError, MAINTENANCE_FILENAME, create_backup,
                         restore_backup, verify_backup)

TMP = Path(tempfile.mkdtemp(prefix="cryopit-ops-"))


def source_dataset(name="source"):
    root = TMP / name
    db = root / "cryopit.db"
    exports = root / "exports"
    exports.mkdir(parents=True)
    conn = sqlite3.connect(db)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("CREATE TABLE sites(site_id TEXT PRIMARY KEY, pit_id TEXT NOT NULL)")
        conn.execute("INSERT INTO sites VALUES('site-1','PIT-001')")
        conn.commit()
    finally:
        conn.close()
    (exports / "WY2026_PIT-001" / "uploads" / "pitwall").mkdir(parents=True)
    (exports / "WY2026_PIT-001" / "uploads" / "pitwall" / "photo.jpg").write_bytes(b"field-photo")
    return db, exports


def test_backup_verify_and_restore_round_trip():
    db, exports = source_dataset("roundtrip")
    bundle = TMP / "roundtrip.zip"
    manifest = create_backup(bundle, db_path=db, export_dir=exports, quiesce_seconds=0)
    assert bundle.is_file()
    assert not (exports / MAINTENANCE_FILENAME).exists()
    assert manifest["format"] == "cryopit-backup-v1"
    verified = verify_backup(bundle)
    assert verified["files"] == manifest["files"]

    restored_db = TMP / "restored" / "cryopit.db"
    restored_exports = TMP / "restored" / "exports"
    result = restore_backup(bundle, db_path=restored_db, export_dir=restored_exports)
    assert result["ok"]
    conn = sqlite3.connect(restored_db)
    try:
        assert conn.execute("SELECT pit_id FROM sites").fetchone()[0] == "PIT-001"
    finally:
        conn.close()
    assert (restored_exports / "WY2026_PIT-001" / "uploads" / "pitwall" / "photo.jpg").read_bytes() == b"field-photo"



def test_backup_excludes_download_staging_scratch():
    db, exports = source_dataset("download-scratch")
    scratch = exports / ".download-staging"
    scratch.mkdir()
    (scratch / "download-active.zip.part").write_bytes(b"scratch-only")
    bundle = TMP / "download-scratch.zip"
    manifest = create_backup(bundle, db_path=db, export_dir=exports, quiesce_seconds=0)
    declared = {item["path"] for item in manifest["files"]}
    assert not any(".download-staging" in path for path in declared)
    with zipfile.ZipFile(bundle) as zf:
        assert not any(".download-staging" in name for name in zf.namelist())
    # Backup must not consume or delete a live download owned by the HTTP path.
    assert (scratch / "download-active.zip.part").read_bytes() == b"scratch-only"


def test_backup_excludes_upload_staging_scratch():
    db, exports = source_dataset("upload-scratch")
    scratch = exports / ".upload-staging"
    scratch.mkdir()
    staged = scratch / "upload-inflight.upload.part"
    staged.write_bytes(b"untrusted-inflight-upload")
    bundle = TMP / "upload-scratch.zip"
    manifest = create_backup(bundle, db_path=db, export_dir=exports, quiesce_seconds=0)
    declared = {item["path"] for item in manifest["files"]}
    assert not any(".upload-staging" in path for path in declared)
    with zipfile.ZipFile(bundle) as zf:
        assert not any(".upload-staging" in name for name in zf.namelist())
    # Backup must not consume or delete an active inbound upload scratch file.
    assert staged.read_bytes() == b"untrusted-inflight-upload"

def _idle_wal_dataset(name):
    root = TMP / name
    db = root / "cryopit.db"
    exports = root / "exports"
    exports.mkdir(parents=True)
    conn = sqlite3.connect(db)
    try:
        assert conn.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() == "wal"
        conn.execute("CREATE TABLE sites(site_id TEXT PRIMARY KEY, pit_id TEXT NOT NULL)")
        conn.execute("INSERT INTO sites VALUES('site-wal','PIT-WAL')")
        conn.commit()
    finally:
        conn.close()
    return root, db, exports


def test_idle_wal_backup_ignores_transient_sidecars():
    """An idle WAL database backs up whether or not SQLite left its -wal/-shm
    files behind. Most SQLite builds delete them when the last connection
    closes; Apple's build keeps them (an empty -wal and a -shm). Opening the
    read-only backup source can also recreate them. Neither is a data change,
    so both states are tested explicitly on every platform rather than
    assuming which one this machine's SQLite produces."""
    sidecars = lambda db: [Path(str(db) + s) for s in ("-wal", "-shm")]

    # State 1: sidecars absent (Linux, Windows, python.org builds).
    root, db, exports = _idle_wal_dataset("idle-wal-clean")
    for f in sidecars(db):
        f.unlink(missing_ok=True)   # safe: no connection is open
    bundle = TMP / "idle-wal-clean.zip"
    create_backup(bundle, db_path=db, export_dir=exports, quiesce_seconds=0)
    assert bundle.is_file()
    verify_backup(bundle)

    # State 2: sidecars left behind after close (Apple's SQLite).
    root, db, exports = _idle_wal_dataset("idle-wal-leftover")
    wal, shm = sidecars(db)
    if not wal.exists():
        wal.write_bytes(b"")
    if not shm.exists():
        shm.write_bytes(b"\0" * 32768)
    bundle = TMP / "idle-wal-leftover.zip"
    create_backup(bundle, db_path=db, export_dir=exports, quiesce_seconds=0)
    assert bundle.is_file()
    verify_backup(bundle)


def test_open_readonly_reads_without_sidecars_and_cannot_write():
    """open_readonly() (backup source, transfer dry run) must read a WAL
    database whose -wal/-shm are absent, as after a restore, and the
    connection it returns must refuse writes on every SQLite build."""
    from cryopit.db import open_readonly
    for name, keep_sidecars in (("ro-none", False), ("ro-kept", True)):
        _root, db, _exports = _idle_wal_dataset(name)
        if not keep_sidecars:
            for s in ("-wal", "-shm"):
                Path(str(db) + s).unlink(missing_ok=True)
        conn = open_readonly(db)
        try:
            assert conn.execute("SELECT pit_id FROM sites").fetchone()[0] == "PIT-WAL"
            try:
                conn.execute("INSERT INTO sites VALUES('x','y')")
                conn.commit()
            except sqlite3.DatabaseError:
                pass
            else:
                raise AssertionError(f"{name}: read-only connection accepted a write")
        finally:
            conn.close()
        check = sqlite3.connect(db)
        try:
            assert check.execute("SELECT count(*) FROM sites").fetchone()[0] == 1
        finally:
            check.close()


def test_restore_refuses_nonempty_targets_without_force_and_keeps_rollback():
    db, exports = source_dataset("force-source")
    bundle = TMP / "force.zip"
    create_backup(bundle, db_path=db, export_dir=exports, quiesce_seconds=0)

    target_db, target_exports = source_dataset("force-target")
    conn = sqlite3.connect(target_db)
    try:
        conn.execute("UPDATE sites SET pit_id='OLD-PIT'")
        conn.commit()
    finally:
        conn.close()
    try:
        restore_backup(bundle, db_path=target_db, export_dir=target_exports)
    except BackupError as exc:
        assert "not empty" in str(exc)
    else:
        raise AssertionError("nonempty restore target was overwritten without --force")

    result = restore_backup(bundle, db_path=target_db, export_dir=target_exports, force=True)
    assert result["previous_database"] and Path(result["previous_database"]).exists()
    assert result["previous_exports"] and Path(result["previous_exports"]).exists()
    conn = sqlite3.connect(target_db)
    try:
        assert conn.execute("SELECT pit_id FROM sites").fetchone()[0] == "PIT-001"
    finally:
        conn.close()


def test_tampered_bundle_is_rejected():
    db, exports = source_dataset("tamper")
    bundle = TMP / "tamper.zip"
    create_backup(bundle, db_path=db, export_dir=exports, quiesce_seconds=0)
    tampered = TMP / "tampered.zip"
    with zipfile.ZipFile(bundle) as src, zipfile.ZipFile(tampered, "w") as dst:
        for info in src.infolist():
            data = src.read(info)
            if info.filename.endswith("photo.jpg"):
                data += b"tampered"
            dst.writestr(info, data)
    try:
        verify_backup(tampered)
    except BackupError as exc:
        assert "mismatch" in str(exc)
    else:
        raise AssertionError("tampered backup passed verification")


def test_undeclared_and_traversal_members_are_rejected():
    db, exports = source_dataset("unsafe")
    bundle = TMP / "unsafe-base.zip"
    create_backup(bundle, db_path=db, export_dir=exports, quiesce_seconds=0)
    extra = TMP / "unsafe-extra.zip"
    with zipfile.ZipFile(bundle) as src, zipfile.ZipFile(extra, "w") as dst:
        for info in src.infolist():
            dst.writestr(info, src.read(info))
        dst.writestr("exports/undeclared.txt", b"no")
    try:
        verify_backup(extra)
    except BackupError as exc:
        assert "undeclared" in str(exc).lower()
    else:
        raise AssertionError("undeclared file was accepted")

    traversal = TMP / "unsafe-traversal.zip"
    with zipfile.ZipFile(bundle) as src, zipfile.ZipFile(traversal, "w") as dst:
        for info in src.infolist():
            dst.writestr(info, src.read(info))
        dst.writestr("../outside.txt", b"no")
    try:
        verify_backup(traversal)
    except BackupError as exc:
        assert "unsafe path" in str(exc).lower()
    else:
        raise AssertionError("path traversal was accepted")


def test_backup_refuses_symlinks_in_export_tree():
    db, exports = source_dataset("symlink")
    outside = TMP / "outside-secret.txt"
    outside.write_text("secret", encoding="utf-8")
    link = exports / "linked-secret.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        return  # platform policy does not permit creating a test symlink
    try:
        create_backup(TMP / "symlink.zip", db_path=db, export_dir=exports,
                      quiesce_seconds=0)
    except BackupError as exc:
        assert "symlink" in str(exc).lower()
    else:
        raise AssertionError("export-tree symlink was included in a backup")


def test_backup_refuses_output_inside_export_tree():
    db, exports = source_dataset("recursive")
    try:
        create_backup(exports / "backup.zip", db_path=db, export_dir=exports,
                      quiesce_seconds=0)
    except BackupError as exc:
        assert "outside" in str(exc)
    else:
        raise AssertionError("recursive backup destination was accepted")


# A session as the real app runs it, in its own process: start CryoPit (which
# opens the database and sweeps its folders) and optionally archive a pit.
_SESSION = """
import sys
import cryopit.web as web
from cryopit import make_app
web._render_figures = lambda payload: (b"png", b"pdf")
client = make_app().test_client()
for pit_id in sys.argv[1:]:
    token = client.get("/api/csrf-token").get_json()["token"]
    pit = {"meta": {"pit_id": pit_id, "campaign": "WY2026", "date": "2026-02-10",
                    "location": "Grand Mesa", "site": "Upper Ridge", "total_depth": 100,
                    "recorded_by": "A", "surveyors": "B", "density_resolution_method": "interval_precedence",
                    "no_instruments": True, "no_tasks": True},
           "weather": {}, "ground": {}, "lwc": [], "ssa": [], "ssa_calibration": {},
           "temperature": [{"height": 100, "temp": -8}, {"height": 0, "temp": -2}],
           "density": [{"top": 100, "bottom": 0, "a": 250, "b": 260, "c": None}],
           "stratigraphy": [], "instruments": [], "attachment_manifest": []}
    reply = client.post("/api/archive", json=pit, headers={"X-CryoPit-CSRF": token})
    assert reply.status_code == 200, reply.get_json()
# Look around as a crew does before entering anything: the form, Home, Saved
# Pits, and opening each saved pit with its photos.
for path in ("/", "/api/workspace", "/readyz", "/api/pits"):
    assert client.get(path).status_code == 200, path
for pit in client.get("/api/pits").get_json()["pits"]:
    for path in (f"/api/load/{pit['site_id']}", f"/api/attachments/{pit['site_id']}"):
        assert client.get(path).status_code == 200, path
"""


def _cryopit(data, *args):
    env = {**os.environ, "CRYOPIT_DATA_DIR": str(data), "PYTHONPATH": str(ROOT)}
    run = subprocess.run([sys.executable, *args], cwd=ROOT, env=env,
                         capture_output=True, text=True, timeout=120)
    out = run.stdout + run.stderr
    assert run.returncode == 0, out
    return out


def test_back_up_keeps_a_new_zip_only_when_something_changed():
    data = TMP / "field-laptop"
    backups = data / "backups"
    def back_up():
        time.sleep(1.1)   # a new name each time, as on separate days
        return _cryopit(data, "-m", "cryopit.ops", "backup", "--quiesce-seconds", "0")
    def zips():
        return sorted(backups.glob("cryopit-*.zip"))

    _cryopit(data, "-c", _SESSION, "DAY1-PIT")             # day 1: a session...
    assert "Backup created and verified" in back_up()      # ...then Back up
    day1 = zips()
    assert len(day1) == 1

    # Day 2: the next crew starts CryoPit, looks around, and clicks Back up
    # before entering anything. Starting and looking are not changes.
    _cryopit(data, "-c", _SESSION)
    out = back_up()
    assert "Nothing has changed since the last backup" in out and str(day1[0]) in out, out
    assert zips() == day1

    # Day 2's session adds a pit: a second ZIP, and day 1's is kept.
    _cryopit(data, "-c", _SESSION, "DAY2-PIT")
    out = back_up()
    assert "Backup created and verified" in out, out
    assert len(zips()) == 2 and day1[0] in zips()
    newest = zips()[-1]
    with zipfile.ZipFile(newest) as zf:
        assert any("DAY1-PIT" in n for n in zf.namelist())   # each ZIP is complete
        assert any("DAY2-PIT" in n for n in zf.namelist())

    # A damaged newest backup is never trusted as "unchanged": a fresh one is made.
    raw = bytearray(newest.read_bytes())
    raw[len(raw) // 3] ^= 0xFF
    newest.write_bytes(bytes(raw))
    os.utime(newest)
    assert "Backup created and verified" in back_up()
    assert len(zips()) == 3

    # An explicit --output (scripts, servers) always gets its file.
    target = TMP / "scheduled.zip"
    out = _cryopit(data, "-m", "cryopit.ops", "backup", "--quiesce-seconds", "0",
                   "--output", str(target))
    assert "Backup created and verified" in out and target.is_file(), out
    assert len(zips()) == 3


def test_a_start_rewrites_nothing():
    import hashlib
    from cryopit.db import init_db
    db = TMP / "starts" / "cryopit.db"
    init_db(db)
    digest = lambda: hashlib.sha256(db.read_bytes()).hexdigest()
    first = digest()
    init_db(db)
    init_db(db)
    assert digest() == first, "starting CryoPit rewrote an up-to-date database"


def test_restore_waits_until_cryopit_is_closed():
    """Restoring under an open CryoPit left it writing to the data moved aside."""
    from cryopit.storage_lifecycle import cryopit_is_open, hold_running_mark
    data, bundle = TMP / "open-laptop", TMP / "open-laptop.zip"
    (data / "exports").mkdir(parents=True)
    conn = sqlite3.connect(data / "cryopit.db")
    conn.execute("CREATE TABLE note(t)")
    conn.commit()
    conn.close()
    _cryopit(data, "-m", "cryopit.ops", "backup", "--output", str(bundle), "--quiesce-seconds", "0")
    restore = ("-m", "cryopit.ops", "restore", str(bundle), "--force")
    assert not cryopit_is_open(data)
    mark = hold_running_mark(data)
    assert cryopit_is_open(data)
    try:
        _cryopit(data, *restore)
        raise RuntimeError("restored under an open CryoPit")
    except AssertionError as refused:
        assert "CryoPit is open, so nothing was restored" in str(refused), refused
    assert not list(data.glob("*.pre-restore-*"))
    mark.close()
    assert not cryopit_is_open(data)
    assert "Restore complete" in _cryopit(data, *restore)


TESTS = [v for k, v in list(globals().items()) if k.startswith("test_")]
if __name__ == "__main__":
    failures = 0
    for test in TESTS:
        try:
            test()
            print("PASS", test.__name__)
        except Exception as exc:
            failures += 1
            print("FAIL", test.__name__, repr(exc))
    if failures:
        raise SystemExit(f"{failures} backup/restore tests failed")
    print(f"{len(TESTS)} backup/restore tests passed")
