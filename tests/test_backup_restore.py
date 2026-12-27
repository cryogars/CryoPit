"""Backup, verify, and restore tests."""
from __future__ import annotations

import contextlib
import errno
import io
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cryopit import ops
from cryopit.ops import BackupError, create_backup, restore_backup, verify_backup
from cryopit.storage_lifecycle import in_maintenance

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
    assert not in_maintenance(exports)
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



def test_photographs_are_not_copied_while_changes_wait():
    """3 GB of photographs kept everyone waiting for as long as it took to copy
    them, and needed 3 GB more on the disk."""
    data = TMP / "photographs"
    photo = data / "exports" / "PIT" / "uploads" / "wall.jpg"
    photo.parent.mkdir(parents=True)
    photo.write_bytes(b"\xff\xd8\xff" + b"x" * 5000)
    conn = sqlite3.connect(data / "cryopit.db")
    conn.execute("CREATE TABLE note(t)")
    conn.commit()
    conn.close()
    write, linked = ops._write_zip, []

    def writing(stage, *args):
        assert not in_maintenance(data / "exports"), "CryoPit goes on while the ZIP is written"
        linked.append(os.path.samefile(stage / "exports/PIT/uploads/wall.jpg", photo))
        # What is changed now is another file, and the backup has the one there was.
        other = photo.with_name("new.tmp")
        other.write_bytes(b"changed")
        os.replace(other, photo)
        return write(stage, *args)

    for number, link in enumerate((os.link, None)):     # and on a disk without hard links
        before = photo.read_bytes()
        bundle = TMP / f"photographs-{number}.zip"
        with patch.object(ops, "_write_zip", writing), \
                patch.object(ops.os, "link", link or (lambda *a: (_ for _ in ()).throw(OSError("no links")))):
            create_backup(bundle, db_path=data / "cryopit.db", export_dir=data / "exports", quiesce_seconds=0)
        verify_backup(bundle)
        with zipfile.ZipFile(bundle) as zf:
            assert zf.read("exports/PIT/uploads/wall.jpg") == before
    assert linked == [True, False] and photo.read_bytes() == b"changed"
    assert not list(data.glob(".cryopit-copy-*"))


def test_changes_wait_only_for_what_changed_meanwhile():
    """3,000 pits are 30,000 files. Changes waited 15 seconds for all of them, and are
    refused after 15. Now the files are taken while CryoPit goes on, and what changed
    by then once more."""
    data = (TMP / "meanwhile").resolve()
    exports = data / "exports"

    def put(name, text):
        (exports / name).parent.mkdir(parents=True, exist_ok=True)
        new = (exports / name).with_name("new.tmp")
        new.write_text(text)
        os.replace(new, exports / name)

    def there():
        return {p.relative_to(data).as_posix(): p.read_text() for p in exports.rglob("*")
                if p.is_file() and ".locks" not in p.parts}
    for name in ("Same/csv/a.csv", "Same/csv/b.csv", "Edited/csv/a.csv", "Deleted/csv/a.csv", "Site/csv/a.csv",
                 "Going/csv/a.csv"):
        put(name, "first " + name)
    conn = sqlite3.connect(data / "cryopit.db")
    conn.execute("CREATE TABLE note(t)")
    conn.commit()
    conn.close()
    scandir, link, hold, waiting, taken = os.scandir, os.link, ops.maintenance, [], []

    def looking(folder):        # a pit is deleted between two looks
        if folder == exports / "Going":
            shutil.rmtree(folder)
        return scandir(folder)

    def linking(source, target):
        if waiting:
            taken.append(Path(source).relative_to(exports).as_posix())
        return link(source, target)

    @contextlib.contextmanager
    def after_the_first_time(*args):
        put("Edited/csv/a.csv", "other " + "Edited/csv/a.csv")      # as long as it was
        put("New/csv/a.csv", "new")
        shutil.rmtree(exports / "Deleted")
        os.rename(exports / "Site", exports / "site")
        with hold(*args):
            waiting.append(True)
            yield
    bundle = TMP / "meanwhile.zip"
    with patch.object(ops.os, "scandir", looking), patch.object(ops.os, "link", linking), \
            patch.object(ops, "maintenance", after_the_first_time):
        create_backup(bundle, db_path=data / "cryopit.db", export_dir=exports, quiesce_seconds=0)
    verify_backup(bundle)
    with zipfile.ZipFile(bundle) as zf:
        held = {n: zf.read(n).decode() for n in zf.namelist() if n.startswith("exports/") and ".locks" not in n}
    assert held == there() and "exports/site/csv/a.csv" in held, held
    assert sorted(t for t in taken if ".locks" not in t) == ["Edited/csv/a.csv", "New/csv/a.csv", "site/csv/a.csv"], taken


def test_a_file_that_cannot_be_taken_stops_the_backup():
    """Windows says "not found" of a path that is too long. A backup without that
    photograph must not look like a good one."""
    data = TMP / "too-long"
    photo = data / "exports" / "PIT" / "uploads" / "wall.jpg"
    photo.parent.mkdir(parents=True)
    photo.write_bytes(b"\xff\xd8\xff")
    conn = sqlite3.connect(data / "cryopit.db")
    conn.execute("CREATE TABLE note(t)")
    conn.commit()
    conn.close()
    copy = shutil.copy2

    def too_long(source, target, **kwargs):
        if Path(source).name == "wall.jpg":
            raise FileNotFoundError(2, "No such file or directory", str(target))
        return copy(source, target, **kwargs)
    bundle = TMP / "too-long.zip"
    try:
        with patch.object(ops.os, "link", too_long), patch.object(ops.shutil, "copy2", too_long):
            create_backup(bundle, db_path=data / "cryopit.db", export_dir=data / "exports", quiesce_seconds=0)
        raise AssertionError("a backup without the photograph was made")
    except FileNotFoundError as exc:
        assert "wall.jpg" in str(exc)
    assert not bundle.exists() and not list(data.glob(".cryopit-copy-*"))


def test_a_photograph_someone_is_looking_at_does_not_fail_the_backup():
    """Windows deletes no name of a file that is open. The second name in the copy
    stayed, and a finished backup was called failed."""
    data = TMP / "looked-at"
    photo = data / "exports" / "PIT" / "uploads" / "wall.jpg"
    photo.parent.mkdir(parents=True)
    photo.write_bytes(b"\xff\xd8\xff")
    conn = sqlite3.connect(data / "cryopit.db")
    conn.execute("CREATE TABLE note(t)")
    conn.commit()
    conn.close()
    unlink = os.unlink

    def in_use(path, **kwargs):
        if Path(path).name == "wall.jpg":
            os.stat(path, **kwargs)
            raise PermissionError(13, "The file is in use", str(path))
        return unlink(path, **kwargs)
    bundle = TMP / "looked-at.zip"
    with patch.object(os, "unlink", in_use):
        create_backup(bundle, db_path=data / "cryopit.db", export_dir=data / "exports", quiesce_seconds=0)
    verify_backup(bundle)
    assert photo.is_file()


def test_only_a_checked_zip_gets_a_backups_name():
    """Someone changes a CSV by hand while the ZIP is written, or the disk writes
    something else than it was given. The ZIP stood there, looking like a backup."""
    db, exports = source_dataset("changed-by-hand")
    photo = next(exports.rglob("photo.jpg"))
    listed = ops._files_in

    def then_changed(stage):
        files = listed(stage)
        photo.write_bytes(b"field-phot0")
        return files
    with patch.object(ops, "_files_in", then_changed):
        try:
            create_backup(TMP / "changed-by-hand.zip", db_path=db, export_dir=exports, quiesce_seconds=0)
        except BackupError as exc:
            assert "checksum mismatch" in str(exc)
        else:
            raise AssertionError("a ZIP that is not what it says was called a backup")
    assert not (TMP / "changed-by-hand.zip").exists() and not list(TMP.glob(".cryopit-copy-*"))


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


def test_someone_reading_is_not_a_change_and_someone_writing_is():
    """On a Mac's folder in Docker, the time of cryopit.db-shm moves when the
    database is only read. A pit written meanwhile must still stop the backup."""
    _root, db, exports = _idle_wal_dataset("read-meanwhile")
    look = ops._source_fingerprint

    def meanwhile(act):
        """After the copy, just before the last look: one while CryoPit goes on, and
        one before and one after the copy that changes wait for."""
        looks = []

        def last(*args, **kwargs):
            looks.append(args)
            if len(looks) == 3:
                act()
            return look(*args, **kwargs)
        return patch.object(ops, "_source_fingerprint", last)

    def someone_reads():
        shm = Path(f"{db}-shm")
        shm.touch()
        os.utime(shm, (1, 1))

    def someone_writes():
        conn = sqlite3.connect(db)
        conn.execute("INSERT INTO sites VALUES('site-2','WRITTEN-MEANWHILE')")
        conn.commit()
        conn.close()
    bundle = TMP / "read-meanwhile.zip"
    with meanwhile(someone_reads):
        create_backup(bundle, db_path=db, export_dir=exports, quiesce_seconds=0)
    verify_backup(bundle)
    try:
        with meanwhile(someone_writes):
            create_backup(TMP / "written-meanwhile.zip", db_path=db, export_dir=exports, quiesce_seconds=0)
        raise AssertionError("a change during the copy went unseen")
    except BackupError as exc:
        assert "changed while the backup was being copied" in str(exc)
    assert not (TMP / "written-meanwhile.zip").exists()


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
        assert "There are pits here already" in str(exc)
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
    with patch.object(ops, "_write_zip", side_effect=AssertionError("written only to be deleted")):
        assert create_backup(backups / "same.zip", db_path=data / "cryopit.db", export_dir=data / "exports",
                             quiesce_seconds=0, unless=day1[0]) is None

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


def test_every_night_into_one_folder_and_the_newest_are_kept():
    db, exports = source_dataset("every-night")
    nights = TMP / "nights"
    nights.mkdir()

    def night(*more, into=nights):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            ops.main(["--data-dir", str(db.parent), "backup", "--quiesce-seconds", "0",
                      "--output", str(into), *more])
        return said.getvalue()

    def there():
        return sorted(p.name for p in nights.iterdir())
    old = [f"cryopit-2026-01-0{day}-020000.zip" for day in (1, 2, 3)]
    others = ["cryopit-before-update.zip", "notes.txt", "pits.zip"]
    for name in (*old, *others):
        (nights / name).write_bytes(b"x")

    said = night("--keep", "3")
    [new] = set(there()) - {*old, *others}
    assert "Backup created and verified" in said and "Older backups deleted: 1" in said, said
    assert there() == sorted([*old[1:], *others, new]), "only the oldest goes, and nobody else's file"
    assert verify_backup(nights / new)["files"]

    # Nothing changed all summer: no new one is made, and the last one stays however old it is.
    said = night("--keep", "3")
    assert "Nothing has changed since the last backup" in said and "deleted" not in said, said
    assert new in there() and len(there()) == 6

    # A clock that was once wrong: the backup just made stays all the same.
    for year in (2098, 2099):
        (nights / f"cryopit-{year}-01-01-000000.zip").write_bytes(b"x")
    (exports / "WY2026_PIT-001" / "note.txt").write_text("changed", "utf-8")
    said = night("--keep", "1")
    [newest] = set(there()) - set(others)
    assert newest != new and not newest.startswith("cryopit-209"), there()
    assert verify_backup(nights / newest)["files"]

    # Without --keep nothing is deleted. A disk that is not connected gets no file in its place.
    (exports / "WY2026_PIT-001" / "note.txt").write_text("changed again", "utf-8")
    night()
    assert len(there()) == 5
    for into, more, why in ((TMP / "not-connected", (), "There is no folder"),
                            (TMP / "one.zip", ("--keep", "3"), "--keep looks after a folder")):
        try:
            night(*more, into=into)
            raise AssertionError(f"{into} was taken")
        except SystemExit as exc:
            assert why in str(exc), exc
        assert not into.exists()


def test_a_start_rewrites_nothing():
    import hashlib
    from cryopit.db import init_db
    db = TMP / "starts" / "cryopit.db"
    init_db(db)

    def digest():       # but for SQLite's own count of changes, which 3.22 raises when there were none
        data = db.read_bytes()
        return hashlib.sha256(data[:24] + data[28:92] + data[96:]).hexdigest()
    first = digest()
    init_db(db)
    init_db(db)
    assert digest() == first, "starting CryoPit rewrote an up-to-date database"


def test_restore_waits_until_cryopit_is_closed():
    """Restoring under an open CryoPit left it writing to the data moved aside."""
    from cryopit.storage_lifecycle import _RUNNING, cryopit_is_open, hold_running_mark
    data, bundle = TMP / "open-laptop", TMP / "open-laptop.zip"
    (data / "exports").mkdir(parents=True)
    conn = sqlite3.connect(data / "cryopit.db")
    conn.execute("CREATE TABLE note(t)")
    conn.commit()
    conn.close()
    _cryopit(data, "-m", "cryopit.ops", "backup", "--output", str(bundle), "--quiesce-seconds", "0")
    restore = ("-m", "cryopit.ops", "restore", str(bundle), "--force")
    assert not cryopit_is_open(data)
    assert hold_running_mark(data) and hold_running_mark(data), "the same program may ask twice"
    assert cryopit_is_open(data)
    try:
        _cryopit(data, *restore)
        raise RuntimeError("restored under an open CryoPit")
    except AssertionError as refused:
        assert "CryoPit is open, so nothing was restored" in str(refused), refused
    assert not list(data.glob("*.pre-restore-*"))
    _RUNNING.pop(os.path.realpath(data)).close()        # CryoPit is closed
    assert not cryopit_is_open(data)
    assert "Restore complete" in _cryopit(data, *restore)


def _files(folder):
    return {f.relative_to(folder).as_posix(): f.read_bytes() for f in folder.rglob("*")
            if f.is_file() and not f.name.startswith(".cryopit-")}


def test_a_restore_that_fails_gives_everything_back():
    """On Windows a folder cannot be moved while a CSV of it is open in Excel.
    The undo then deleted the pits that had not been moved yet."""
    from unittest.mock import patch
    db, exports = source_dataset("excel-source")
    bundle = TMP / "excel.zip"
    create_backup(bundle, db_path=db, export_dir=exports, quiesce_seconds=0)
    db, exports = source_dataset("excel-target")
    (exports / "WY2026_PIT-001" / "note.txt").write_text("mine")
    before = _files(db.parent)
    really = os.replace
    for stuck in (exports, db):
        def replace(source, target, stuck=stuck):
            if Path(source) == stuck.resolve():
                raise PermissionError(13, "in use by another program", str(source))
            return really(source, target)
        with patch("os.replace", replace):
            try:
                restore_backup(bundle, db_path=db, export_dir=exports, force=True)
            except PermissionError:
                pass
            else:
                raise AssertionError("the restore went on")
        assert _files(db.parent) == before, sorted(_files(db.parent))
    restore_backup(bundle, db_path=db, export_dir=exports, force=True)
    assert not (exports / "WY2026_PIT-001" / "note.txt").exists()


def test_exports_can_be_a_mount_of_its_own():
    """In Docker on a server the database is in a volume and exports is mounted
    into it (docs/DEPLOYMENT.md). Such a folder cannot be renamed, and nothing can
    be renamed or linked across its edge: backups were made there, and none of
    them could be brought back."""
    db, exports = source_dataset("mount-source")
    db, exports = db.resolve(), exports.resolve()
    (exports / "lost+found").mkdir()
    linked = []

    def at_the_edge(real):
        def act(source, target):
            ends = [exports in Path(p).parents for p in (source, target)]
            if exports in (Path(source), Path(target)):
                raise OSError(errno.EBUSY, "Device or resource busy", str(source))
            if ends[0] != ends[1]:
                raise OSError(errno.EXDEV, "Invalid cross-device link", str(source))
            linked.append(real is link)
            return real(source, target)
        return act
    link = os.link
    with patch.multiple(os, replace=at_the_edge(os.replace), rename=at_the_edge(os.rename), link=at_the_edge(link)):
        bundle = TMP / "mount.zip"
        create_backup(bundle, db_path=db, export_dir=exports, quiesce_seconds=0)
        assert True in linked, "nor are photographs copied there while changes wait"
        before = _files(db.parent)
        photo = exports / "WY2026_PIT-001" / "uploads" / "pitwall" / "photo.jpg"
        photo.write_bytes(b"changed since")
        (exports / "WY2026_NEW").mkdir()
        (exports / "WY2026_NEW" / "note.txt").write_text("mine")
        changed = _files(db.parent)

        really, tries = os.replace, []
        def fails_late(source, target):
            tries.append(source)
            if len(tries) == 3:
                raise PermissionError(13, "in use by another program", str(source))
            return really(source, target)
        with patch("os.replace", fails_late):
            try:
                restore_backup(bundle, db_path=db, export_dir=exports, force=True)
            except PermissionError:
                pass
            else:
                raise AssertionError("the restore went on")
        assert _files(db.parent) == changed, "all as it was"

        for _ in range(2):      # and a second time, beside what the first one kept
            result = restore_backup(bundle, db_path=db, export_dir=exports, force=True)
            assert photo.read_bytes() == b"field-photo" and not (exports / "WY2026_NEW").exists()
        kept = sorted(exports.glob(".pre-restore-*"))
        assert len(kept) == 2 and result["previous_exports"] == str(kept[1])
        assert (kept[0] / "WY2026_NEW" / "note.txt").read_text() == "mine"
        # What was kept is not a pit: not in the next backup, and no reason to ask for --force.
        create_backup(TMP / "mount-2.zip", db_path=db, export_dir=exports, quiesce_seconds=0)
        assert verify_backup(TMP / "mount-2.zip")["files"] == verify_backup(bundle)["files"]
    assert not list(db.parent.rglob(".cryopit-copy-*")) and (exports / "lost+found").is_dir()
    assert before.keys() <= _files(db.parent).keys()


def test_a_restore_keeps_the_pits_still_in_the_log():
    """After a crash the newest pits can be in the database's -wal only. The
    restore deleted it, so the copy it keeps lacked them."""
    db, exports = source_dataset("crash-source")
    bundle = TMP / "crash.zip"
    create_backup(bundle, db_path=db, export_dir=exports, quiesce_seconds=0)
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("INSERT INTO sites VALUES('site-2','JUST-ARCHIVED')")
    conn.commit()
    crashed = TMP / "crashed"
    shutil.copytree(exports, crashed / "exports")
    for name in ("cryopit.db", "cryopit.db-wal"):     # as the disk is when the power goes
        shutil.copy(db.with_name(name), crashed)
    conn.close()
    assert (crashed / "cryopit.db-wal").stat().st_size
    kept = restore_backup(bundle, db_path=crashed / "cryopit.db", export_dir=crashed / "exports",
                          force=True)["previous_database"]
    conn = sqlite3.connect(kept)
    try:
        assert ("JUST-ARCHIVED",) in conn.execute("SELECT pit_id FROM sites").fetchall()
    finally:
        conn.close()


def test_a_killed_backup_does_not_stop_cryopit():
    """It used to leave a file behind, and CryoPit then took no pits, also
    after a restart."""
    from cryopit.storage_lifecycle import MaintenanceBusy, maintenance
    data = TMP / "killed"
    (data / "exports").mkdir(parents=True)
    at_work = subprocess.Popen(
        [sys.executable, "-c", "import sys,time\nfrom cryopit.storage_lifecycle import maintenance\n"
         "with maintenance(sys.argv[1]):\n print('on', flush=True)\n time.sleep(60)", str(data / "exports")],
        cwd=ROOT, stdout=subprocess.PIPE, text=True)
    assert at_work.stdout.readline().strip() == "on"
    assert in_maintenance(data / "exports")
    try:
        with maintenance(data / "exports"):
            raise AssertionError("two at once")
    except MaintenanceBusy:
        pass
    at_work.kill()
    at_work.wait()
    at_work.stdout.close()
    for _ in range(50):      # Windows may take a moment to let go
        if not in_maintenance(data / "exports"):
            break
        time.sleep(0.1)
    assert not in_maintenance(data / "exports")
    (data / ".cryopit-maintenance").chmod(0o444)     # another account's, say
    with maintenance(data / "exports"):
        assert in_maintenance(data / "exports")


def test_a_damaged_zip_is_refused_in_one_sentence():
    db, exports = source_dataset("damaged")
    bundle = TMP / "damaged.zip"
    create_backup(bundle, db_path=db, export_dir=exports, quiesce_seconds=0)
    good = bundle.read_bytes()
    flipped = bytearray(good)
    flipped[good.index(b"field-photo")] ^= 1
    for name, data in (("cut off", good[:len(good) // 2]), ("changed", bytes(flipped)),
                       ("empty", b""), ("a photo", b"\xff\xd8\xff" + bytes(500))):
        bundle.write_bytes(data)
        try:
            _cryopit(db.parent, "-m", "cryopit.ops", "restore", str(bundle), "--force")
        except AssertionError as said:
            assert str(said).startswith("NOT DONE: This ZIP is damaged or not complete."), (name, said)
        else:
            raise AssertionError(f"restored from a ZIP that is {name}")
    assert not list(db.parent.glob("*.pre-restore-*"))


def test_a_new_computer_needs_no_force():
    """CryoPit was started once there: it has a database and folders, no pits."""
    data = TMP / "field-laptop-2"
    _cryopit(data, "-c", _SESSION, "TO-RESTORE")
    bundle = TMP / "new-computer.zip"
    _cryopit(data, "-m", "cryopit.ops", "backup", "--output", str(bundle), "--quiesce-seconds", "0")
    new = TMP / "new-computer"
    _cryopit(new, "-c", _SESSION)
    restore = ("-m", "cryopit.ops", "restore", str(bundle))
    assert "Restore complete" in _cryopit(new, *restore)
    try:
        _cryopit(new, *restore)
    except AssertionError as said:
        assert "There are pits here already" in str(said), said
    else:
        raise AssertionError("replaced pits without being told to")


def test_unfinished_copies_are_removed_a_day_later():
    db, exports = source_dataset("leftovers")
    today, old = db.parent / ".cryopit-copy-today", db.parent / ".cryopit-copy-old"
    for folder in (today, old):
        folder.mkdir()
        (folder / "photo.jpg").write_bytes(b"x")
    os.utime(old, (time.time() - 2 * 86400,) * 2)
    old_zip = TMP / "to" / ".cryopit-copy-old.zip"
    old_zip.parent.mkdir()
    old_zip.write_bytes(b"x")
    os.utime(old_zip, (time.time() - 2 * 86400,) * 2)
    create_backup(TMP / "to" / "leftovers.zip", db_path=db, export_dir=exports, quiesce_seconds=0)
    assert today.is_dir() and not old.exists() and not old_zip.exists()
    assert [p.name for p in (TMP / "to").iterdir()] == ["leftovers.zip"]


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
