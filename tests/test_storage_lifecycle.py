"""Shared storage lock and crash-durability tests."""
from __future__ import annotations

import builtins
import contextlib
import io
import logging
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import types
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="cryopit-storage-"))
os.environ["CRYOPIT_DATA_DIR"] = str(TMP)
DB_FILE = str(TMP / "cryopit.db")
EXPORTS_DIR = str(TMP / "exports")

# archive_lifecycle imports repository -> auth. The storage tests do not need a
# live Flask app, so provide the same tiny request-context seam used by the
# earlier integration suites.
flask_stub = types.ModuleType("flask")
flask_stub.has_request_context = lambda: False
flask_stub.request = types.SimpleNamespace(headers={})
flask_stub.abort = lambda code, description=None: (_ for _ in ()).throw(RuntimeError(code))
sys.modules.setdefault("flask", flask_stub)
sys.path.insert(0, str(ROOT))

from cryopit import archive_lifecycle as archive
from cryopit import attachment_storage as attachments
from cryopit import db
from cryopit import storage_lifecycle as lifecycle
from cryopit.upload_staging import stage_upload_stream


def reset():
    db_path = Path(DB_FILE)
    export = Path(EXPORTS_DIR)
    if db_path.exists():
        db_path.unlink()
    if export.exists():
        import shutil
        shutil.rmtree(export)
    db.init_db()


def test_archive_and_attachment_operations_share_one_lock():
    reset()
    archive_entered = threading.Event()
    attachment_attempted = threading.Event()
    attachment_entered = threading.Event()
    release_archive = threading.Event()

    def hold_archive():
        with archive.archive_lock():
            archive_entered.set()
            assert release_archive.wait(3)

    def enter_attachment():
        assert archive_entered.wait(3)
        attachment_attempted.set()
        with attachments.attachment_lock():
            attachment_entered.set()

    first = threading.Thread(target=hold_archive, daemon=True)
    second = threading.Thread(target=enter_attachment, daemon=True)
    first.start(); second.start()
    assert archive_entered.wait(3)
    assert attachment_attempted.wait(3)
    # The attachment must remain outside until the archive releases the shared
    # lifecycle lock. Separate per-feature lock files would fail this assertion.
    assert not attachment_entered.wait(0.15)
    release_archive.set()
    assert attachment_entered.wait(3)
    first.join(3); second.join(3)
    assert not first.is_alive() and not second.is_alive()
    assert (Path(EXPORTS_DIR) / ".locks" / "storage.lock").is_file()
    assert not (Path(EXPORTS_DIR) / ".locks" / "archive.lock").exists()
    assert not (Path(EXPORTS_DIR) / ".locks" / "attachments.lock").exists()


def test_stale_export_folder_is_rejected_before_any_old_path_is_created():
    reset()
    site_id = "site-stale-folder"
    conn = sqlite3.connect(DB_FILE)
    try:
        conn.execute(
            "INSERT INTO sites(site_id,pit_id,owner,raw_json,export_folder,pending_export_folder) "
            "VALUES(?,?,?,?,?,NULL)",
            (site_id, "PIT-1", "local", "{}", "new-folder"),
        )
        conn.commit()
    finally:
        conn.close()
    (Path(EXPORTS_DIR) / "new-folder").mkdir(parents=True)

    try:
        attachments.adopt_staged_file(
            "old-folder", "queue-stale",
            stage_upload_stream(io.BytesIO(b"photo"), max_bytes=99).path,
            site_id=site_id, owner="local",
        )
    except attachments.AttachmentConflict as exc:
        assert "archived again meanwhile" in str(exc)
    else:
        raise AssertionError("stale export folder was accepted")
    assert not (Path(EXPORTS_DIR) / "old-folder").exists()


def test_missing_process_lock_emits_one_visible_warning():
    reset()
    real_import = builtins.__import__

    def import_without_fcntl(name, *args, **kwargs):
        if name == "fcntl":
            raise ImportError("simulated platform without flock")
        return real_import(name, *args, **kwargs)

    lifecycle._WARNED_PROCESS_LOCK = False
    records = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(record)

    handler = Capture()
    logger = logging.getLogger(lifecycle.__name__)
    logger.addHandler(handler)
    old_level = logger.level
    logger.setLevel(logging.WARNING)
    try:
        with mock.patch("builtins.__import__", side_effect=import_without_fcntl):
            with lifecycle.storage_lock(Path(EXPORTS_DIR)):
                pass
            with lifecycle.storage_lock(Path(EXPORTS_DIR)):
                pass
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)
    messages = [r.getMessage() for r in records if "Cross-process storage locking" in r.getMessage()]
    assert len(messages) == 1
    assert "multiple workers" in messages[0]


def test_durable_replace_syncs_the_published_directory_entry():
    root = TMP / "durability"
    root.mkdir(parents=True, exist_ok=True)
    source = root / "source.tmp"
    target = root / "target.dat"
    source.write_bytes(b"durable")
    synced = []
    original = lifecycle.fsync_directory
    lifecycle.fsync_directory = lambda path: synced.append(Path(path))
    try:
        lifecycle.durable_replace(source, target)
    finally:
        lifecycle.fsync_directory = original
    assert target.read_bytes() == b"durable"
    assert root in synced


def test_windows_flushes_through_a_handle_that_can_write():
    """Through one that only reads, Windows flushes nothing. But a file that is
    read-only, or open in Excel, is no reason for an archive to fail."""
    free, held, modes = TMP / "free.csv", TMP / "held.csv", []
    TMP.mkdir(parents=True, exist_ok=True)
    for path in (free, held):
        path.write_bytes(b"1,2")
    free, held = str(free), str(held)

    def opening(path, mode):
        modes.append(mode)
        if path == held:
            raise PermissionError(13, "in use", path)
        return builtins.open(path, mode)
    with mock.patch.object(lifecycle, "open", opening, create=True):
        with mock.patch.object(os, "name", "nt"):
            lifecycle.fsync_file(free)
            lifecycle.fsync_file(held)
        with mock.patch.object(os, "name", "posix"):
            lifecycle.fsync_file(free)
            try:
                lifecycle.fsync_file(held)
                raise AssertionError("a file that cannot be read was passed over")
            except PermissionError:
                pass
    assert modes == ["r+b", "r+b", "rb", "rb"]


def test_what_root_leaves_goes_to_the_account_that_has_the_folder():
    """After a restore with sudo everything was root's, and CryoPit, which runs as
    another account, did not start. Who is root is pretended here; CI does it for real."""
    if os.name == "nt":
        return
    data = TMP / "account"
    pit = data / "exports" / "PIT"
    pit.mkdir(parents=True)
    for name in ("cryopit.db", "exports/PIT/roots.csv", "exports/PIT/ours.csv"):
        (data / name).write_text("x")
    (pit / "link").symlink_to("/etc/hosts")
    stat, given = os.stat, []

    def pretend(path, **kwargs):
        real = stat(path, **kwargs)
        uid = 0 if kwargs.get("dir_fd") is not None and path != "ours.csv" else 1234
        return types.SimpleNamespace(st_uid=uid, st_gid=99, st_mode=real.st_mode, st_dev=real.st_dev, st_ino=real.st_ino)

    def chown(name, uid, gid, *, dir_fd, follow_symlinks):
        assert (uid, gid, follow_symlinks) == (1234, 99, False)
        given.append(name)
    with mock.patch.object(os, "chown", chown), mock.patch.object(os, "stat", pretend):
        with mock.patch.object(os, "geteuid", lambda: 501):
            lifecycle.give_to_its_account(data)
            assert not given, "only root can, and only root needs to"
        with mock.patch.object(os, "geteuid", lambda: 0):
            lifecycle.give_to_its_account(data / "not there")
            lifecycle.give_to_its_account(data)
    assert sorted(given) == ["PIT", "cryopit.db", "exports", "link", "roots.csv"], given


def test_a_full_or_locked_disk_is_said_in_plain_words():
    import errno
    import os
    import sqlite3
    from cryopit.fileutil import DB_IN_USE, DISK_FULL, DISK_LOCKED, disk_problem
    here = str(TMP)
    os.makedirs(here, exist_ok=True)
    assert disk_problem(OSError(errno.ENOSPC, "No space left on device"), here) == DISK_FULL
    assert disk_problem(PermissionError(errno.EACCES, "Permission denied"), here) == DISK_LOCKED
    # the cause counts, however it was wrapped
    try:
        try:
            raise OSError(errno.ENOSPC, "No space left on device")
        except OSError as exc:
            raise RuntimeError("publication failed") from exc
    except RuntimeError as exc:
        assert disk_problem(exc, here) == DISK_FULL
    # SQLite's "disk I/O error" says nothing: the disk is asked, and is fine here
    assert disk_problem(sqlite3.OperationalError("disk I/O error"), here) is None
    assert disk_problem(ValueError("something else"), here) is None
    # with next to no room it is that, though what did not fit was cleared away
    vague = sqlite3.OperationalError("disk I/O error")
    vague.sqlite_errorcode = 4874                       # SQLITE_IOERR_SHMSIZE
    usage = shutil.disk_usage(here)
    with mock.patch("cryopit.fileutil.shutil.disk_usage", lambda _: usage._replace(free=2 << 20)):
        assert disk_problem(vague, here) == DISK_FULL
        assert disk_problem(sqlite3.OperationalError("no such table: t"), here) is None
    # what it does say counts at once: no room, or another program has the database
    said = {}
    with contextlib.closing(sqlite3.connect(TMP / "held.db", isolation_level=None)) as other, \
            contextlib.closing(sqlite3.connect(TMP / "held.db", isolation_level=None, timeout=0)) as ours:
        ours.execute("CREATE TABLE t(x)")
        ours.execute(f"PRAGMA max_page_count={ours.execute('PRAGMA page_count').fetchone()[0]}")
        other.execute("BEGIN EXCLUSIVE")
        for what in (DB_IN_USE, DISK_FULL):
            try:
                ours.execute("INSERT INTO t VALUES (?)", ("x" * 50_000,))
            except sqlite3.OperationalError as exc:
                said[what] = disk_problem(exc, here)
            if other.in_transaction:
                other.execute("ROLLBACK")
    assert said == {DB_IN_USE: DB_IN_USE, DISK_FULL: DISK_FULL}, said
    if os.name != "nt" and os.geteuid():
        locked = TMP / "locked"
        locked.mkdir(parents=True, exist_ok=True)
        locked.chmod(0o500)
        try:
            assert disk_problem(sqlite3.OperationalError("disk I/O error"), str(locked)) == DISK_LOCKED
        finally:
            locked.chmod(0o700)


def test_a_folder_that_is_gone_is_said_at_once():
    """Its drive was pulled out, or someone moved it. The error of the small write that
    asks the disk led back to SQLite's, and so round for ever, at full speed."""
    import errno
    from cryopit.fileutil import DISK_AWAY, DISK_LOCKED, disk_problem, stop_reason
    gone, really = TMP / "pulled out" / "CryoPit-data", open

    def said(how, folder):
        answers = []

        def ask():
            try:
                sqlite3.connect(gone / "cryopit.db")    # "unable to open database file"
            except sqlite3.OperationalError as exc:
                answers.append(how(exc, str(folder)))
        asking = threading.Thread(target=ask, daemon=True)
        asking.start()
        asking.join(10)
        return answers

    assert said(disk_problem, gone) == [DISK_AWAY]
    assert said(stop_reason, gone) == [DISK_AWAY]
    assert not gone.parent.exists()
    # A folder that takes no file is asked once: on Windows, tempfile would try for days.
    for number, answer in ((errno.EACCES, DISK_LOCKED), (errno.EIO, None)):
        tried = []

        def refuse(path, *how, **more):
            if Path(path).parent != TMP:
                return really(path, *how, **more)
            tried.append(path)
            raise OSError(number, os.strerror(number), str(path))
        with mock.patch("builtins.open", refuse):
            assert said(disk_problem, TMP) == [answer], number
        assert len(tried) == 1, tried
    before = sorted(os.listdir(TMP))
    assert said(disk_problem, TMP) == [None] and sorted(os.listdir(TMP)) == before     # it leaves nothing


def test_a_copy_that_is_done_just_then_stops_no_other():
    """Each task clears its own folder away, also while another one looks for
    what a crash left behind."""
    here, listing = TMP / "busy", Path.glob
    (here / ".cryopit-copy-another").mkdir(parents=True)

    def glob(folder, pattern):
        for path in listing(folder, pattern):
            path.rmdir()
            yield path
    with mock.patch.object(Path, "glob", glob), lifecycle.scratch(here) as mine:
        assert Path(mine).is_dir()
    assert not any(here.iterdir())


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
        raise SystemExit(f"{failures} storage-lifecycle tests failed")
    print(f"{len(TESTS)} storage-lifecycle tests passed")
