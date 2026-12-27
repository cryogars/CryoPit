"""Shared storage lifecycle locking and best-effort crash durability.

Pit-folder publication and attachment publication touch the same directory
namespace. They therefore use one lock, rather than independent archive and
attachment locks that can race while a pit folder is being renamed.

The in-process lock is always available. On POSIX, ``flock`` also excludes
other CryoPit processes. Where process locking is unavailable, CryoPit logs a
warning and remains safe only when run as a single application process.
"""
from __future__ import annotations

import contextlib
import errno
import logging
import os
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path

_LOG = logging.getLogger(__name__)
_THREAD_LOCK = threading.RLock()
_LOCAL = threading.local()
_WARNED_PROCESS_LOCK = False
_WARNED_DIR_SYNC = False
_WARNED_FILE_SYNC = False


def _warn_process_lock_once(exc: BaseException) -> None:
    global _WARNED_PROCESS_LOCK
    if _WARNED_PROCESS_LOCK:
        return
    _WARNED_PROCESS_LOCK = True
    _LOG.warning(
        "Cross-process storage locking is unavailable (%s). "
        "CryoPit remains thread-safe in one process, but multiple workers or "
        "processes must not share this database/export directory.",
        exc,
    )


def _warn_dir_sync_once(exc: BaseException) -> None:
    global _WARNED_DIR_SYNC
    if _WARNED_DIR_SYNC:
        return
    _WARNED_DIR_SYNC = True
    _LOG.warning(
        "Directory fsync is unavailable on this platform/filesystem (%s). "
        "Atomic renames remain recoverable, but sudden power loss may delay "
        "directory-entry durability.",
        exc,
    )


def _warn_file_sync_once(exc: BaseException) -> None:
    global _WARNED_FILE_SYNC
    if _WARNED_FILE_SYNC:
        return
    _WARNED_FILE_SYNC = True
    _LOG.warning(
        "File fsync is unavailable on this platform/filesystem (%s). "
        "CryoPit operations remain journaled and recoverable, but sudden power "
        "loss may occur before recently written bytes reach stable storage.",
        exc,
    )


def _unsupported_sync_error(exc: OSError) -> bool:
    return exc.errno in {
        errno.EACCES, errno.EBADF, errno.EINVAL, errno.ENOTSUP,
        getattr(errno, "EOPNOTSUPP", errno.ENOTSUP),
    }


@contextlib.contextmanager
def storage_lock(export_root: str | os.PathLike[str]):
    """Serialize every archive/attachment filesystem lifecycle operation.

    The lock is re-entrant within a thread. Only the outermost acquisition for
    a given export root opens and locks the shared lock file, preventing nested
    recovery helpers from accidentally releasing another layer's process lock.
    """
    root = Path(export_root).resolve()
    key = os.fspath(root)
    with _THREAD_LOCK:
        depths = getattr(_LOCAL, "depths", None)
        if depths is None:
            depths = {}
            _LOCAL.depths = depths
        depth = depths.get(key, 0)
        if depth:
            depths[key] = depth + 1
            try:
                yield
            finally:
                depths[key] -= 1
                if depths[key] == 0:
                    depths.pop(key, None)
            return

        root.mkdir(parents=True, exist_ok=True)
        lock_dir = root / ".locks"
        lock_dir.mkdir(parents=True, exist_ok=True)
        fh = open(lock_dir / "storage.lock", "a+b")
        locked = False
        depths[key] = 1
        try:
            try:
                import fcntl  # POSIX only
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
                locked = True
            except (ImportError, OSError) as exc:
                _warn_process_lock_once(exc)
            yield
        finally:
            if locked:
                try:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                except (ImportError, OSError) as exc:
                    _LOG.warning("Could not release CryoPit process lock cleanly: %s", exc)
            depths.pop(key, None)
            fh.close()


RUNNING_NAME = ".cryopit-running"


def _try_lock(fh, *, shared: bool) -> bool | None:
    """Lock an open file without waiting. False when another program holds it,
    None where files cannot be locked. The system lets go when a program ends,
    however it ends."""
    try:
        import fcntl
    except ImportError:
        try:
            import msvcrt
        except ImportError:
            return None
        try:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
    try:
        fcntl.flock(fh.fileno(), (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False
    except OSError:
        return None


def _unlock(fh) -> None:
    """Let go of an open file at once. Closing it does that elsewhere; Windows
    may take its time."""
    try:
        import msvcrt
    except ImportError:
        return
    try:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass


_RUNNING: dict[str, object] = {}    # the marks this program holds, by data folder


def hold_running_mark(data_dir) -> bool:
    """Mark the data folder as open in this CryoPit until it ends: a restore does
    not replace the data under it, and a second CryoPit does not clear away what
    this one is working on. False when another one has it open."""
    root = os.path.realpath(data_dir)
    if root in _RUNNING:
        return True
    try:
        os.makedirs(root, exist_ok=True)
        fh = open(os.path.join(root, RUNNING_NAME), "a+b")
    except OSError:
        return True     # not to be written to: opening the database says why
    for _ in range(20):         # cryopit_is_open() has it for an instant
        if _try_lock(fh, shared=False) is not False:
            _RUNNING[root] = fh
            return True
        time.sleep(0.05)
    fh.close()
    return False


def cryopit_is_open(data_dir) -> bool:
    """True while a CryoPit holds the mark on this data folder."""
    mark = Path(data_dir) / RUNNING_NAME
    if not mark.exists():
        return False
    with open(mark, "a+b") as fh:
        got = _try_lock(fh, shared=False)
        if got:
            _unlock(fh)
        return got is False


MAINTENANCE_NAME = ".cryopit-maintenance"


class MaintenanceBusy(RuntimeError):
    """A backup, a transfer or a restore is at work on this data already."""


def _maintenance_mark(export_root) -> Path:
    # Beside the export folder, not in it: a restore moves that folder.
    return Path(export_root).resolve().with_name(MAINTENANCE_NAME)


def _open_mark(mark: Path):
    # Another account may have made it (a backup run as root): reading is
    # enough for a lock.
    try:
        return open(mark, "a+b")
    except PermissionError:
        return open(mark, "rb")


@contextlib.contextmanager
def maintenance(export_root):
    """Keep changes out while a backup, a transfer or a restore needs the data
    to stand still.

    The lock on the file counts, not the file: the system lets go of a lock
    when its program ends, however it ends. So a closed window or a power cut
    in the middle of a backup never leaves CryoPit refusing pits.
    """
    mark = _maintenance_mark(export_root)
    mark.parent.mkdir(parents=True, exist_ok=True)
    with _open_mark(mark) as fh:
        for _ in range(40):   # a request that is asking holds it for an instant
            if _try_lock(fh, shared=False) is not False:
                break
            time.sleep(0.05)
        else:
            raise MaintenanceBusy("Another backup, transfer or restore is running. "
                                  "Wait until it is done, then try again.")
        try:
            yield
        finally:
            _unlock(fh)


_ASKING = threading.Lock()


def in_maintenance(export_root) -> bool:
    """True while a backup, a transfer or a restore keeps changes out."""
    mark = _maintenance_mark(export_root)
    if not mark.exists():
        return False
    # One question at a time: Windows has no shared locks, so two at once
    # would take each other for a backup.
    with _ASKING, _open_mark(mark) as fh:
        got = _try_lock(fh, shared=True)
        if got:
            _unlock(fh)
        return got is False


SCRATCH = ".cryopit-copy-"
_SCRATCH_SECONDS = 24 * 3600


def scratch_file(folder: str | os.PathLike[str], suffix: str) -> Path:
    """The name for a file about to be written in folder and then renamed.

    Unfinished copies that a closed window or a power cut left there go first,
    a day later at the earliest: until then one could be another command's.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob(SCRATCH + "*"):
        with contextlib.suppress(OSError):      # another task's, which was done with it just then
            if time.time() - old.stat().st_mtime > _SCRATCH_SECONDS:
                shutil.rmtree(old, ignore_errors=True)
                if old.is_file():
                    old.unlink()
    return folder / f"{SCRATCH}{uuid.uuid4().hex[:8]}{suffix}"


def scratch(folder: str | os.PathLike[str]):
    """A private folder for a copy in progress, gone when the work is done. On
    the same disk as the data, so putting it in place is only a rename. What cannot
    go (Windows keeps a photograph that someone is looking at) goes a day later:
    the work is done all the same."""
    scratch_file(folder, "")
    return tempfile.TemporaryDirectory(prefix=SCRATCH, dir=folder, ignore_cleanup_errors=True)


def ensure_directory(path: str | os.PathLike[str]) -> Path:
    """Create a directory tree and durably publish newly created components."""
    target = Path(path)
    missing = []
    cursor = target
    while not cursor.exists():
        missing.append(cursor)
        cursor = cursor.parent
    target.mkdir(parents=True, exist_ok=True)
    for created in reversed(missing):
        fsync_directory(created)
        fsync_directory(created.parent)
    return target


def fsync_handle(handle) -> None:
    """Flush an open file handle, degrading visibly on unsupported filesystems."""
    try:
        os.fsync(handle.fileno())
    except OSError as exc:
        if _unsupported_sync_error(exc):
            _warn_file_sync_once(exc)
            return
        raise


def fsync_file(path: str | os.PathLike[str]) -> None:
    """Flush one closed regular file to stable storage when supported."""
    # Windows flushes only a file that is open for writing; elsewhere one that
    # may only be read is flushed too.
    windows = os.name == "nt"
    try:
        with open(path, "r+b" if windows else "rb") as fh:
            fsync_handle(fh)
    except PermissionError as exc:
        if not windows:
            raise
        _warn_file_sync_once(exc)       # read-only, or another program has it open


def fsync_directory(path: str | os.PathLike[str]) -> None:
    """Best-effort directory-entry durability after rename/unlink."""
    p = Path(path)
    flags = os.O_RDONLY
    if hasattr(os, "O_DIRECTORY"):
        flags |= os.O_DIRECTORY
    try:
        fd = os.open(p, flags)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError as exc:
        # Windows and some network filesystems do not support opening/fsyncing
        # directories. The journal/pending state still makes operations
        # recoverable, so this is a visible degradation rather than a failure.
        if _unsupported_sync_error(exc):
            _warn_dir_sync_once(exc)
            return
        raise


def sync_tree(root: str | os.PathLike[str]) -> None:
    """Flush every file and directory in a complete staged publication tree."""
    base = Path(root)
    if not base.exists():
        return
    files = sorted((p for p in base.rglob("*") if p.is_file()), key=lambda p: len(p.parts))
    for path in files:
        fsync_file(path)
    dirs = sorted((p for p in base.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True)
    for path in dirs:
        fsync_directory(path)
    fsync_directory(base)


def durable_replace(source: str | os.PathLike[str], target: str | os.PathLike[str]) -> None:
    """Atomically replace ``target`` and sync affected directory entries."""
    src = Path(source)
    dst = Path(target)
    os.replace(src, dst)
    fsync_directory(dst.parent)
    if src.parent != dst.parent:
        fsync_directory(src.parent)


COPYING = ".transfer.tmp"       # how the name of a file ends while it is copied


def copy_name(target: Path) -> Path:
    """A short name beside target: the target's own name in it would make a
    long photo's path too long for Windows."""
    return target.with_name(f".{uuid.uuid4().hex[:12]}{COPYING}")


def durable_copy(source: str | os.PathLike[str], target: str | os.PathLike[str]) -> None:
    """Copy a file so that target is there whole, or not at all."""
    dst = Path(target)
    ensure_directory(dst.parent)
    temp = copy_name(dst)
    try:
        shutil.copyfile(source, temp)
        fsync_file(temp)
        durable_replace(temp, dst)
    finally:
        temp.unlink(missing_ok=True)


def durable_rename(source: str | os.PathLike[str], target: str | os.PathLike[str]) -> None:
    """Atomically rename ``source`` and sync affected directory entries."""
    src = Path(source)
    dst = Path(target)
    os.rename(src, dst)
    fsync_directory(dst.parent)
    if src.parent != dst.parent:
        fsync_directory(src.parent)


def durable_unlink(path: str | os.PathLike[str], *, missing_ok: bool = False) -> None:
    """Delete a file and sync its containing directory."""
    p = Path(path)
    try:
        p.unlink()
    except FileNotFoundError:
        if missing_ok:
            return
        raise
    fsync_directory(p.parent)


def give_to_its_account(data_dir: str | os.PathLike[str]) -> None:
    """What a command run as root (with sudo) left in the data folder goes to the
    account that has the folder. CryoPit runs as that one, and may not change what is
    root's: after a restore it did not start."""
    if not hasattr(os, "geteuid") or os.geteuid() != 0 or not os.path.isdir(data_dir):
        return
    whose = os.stat(data_dir)
    if whose.st_uid == 0:
        return
    for _, folders, files, here in os.fwalk(data_dir):
        for name in folders + files:
            with contextlib.suppress(OSError):      # gone just then: CryoPit can be open
                if os.stat(name, dir_fd=here, follow_symlinks=False).st_uid == 0:
                    os.chown(name, whose.st_uid, whose.st_gid, dir_fd=here, follow_symlinks=False)


def durable_rmtree(path: str | os.PathLike[str]) -> None:
    """Remove a directory tree and sync its parent directory."""
    p = Path(path)
    if not p.exists():
        return
    parent = p.parent
    shutil.rmtree(p)
    fsync_directory(parent)
