"""Small file helpers shared by archiving, attachments, backup and transfer.

Standard library only, so any module can import it without an import cycle.
"""
import contextlib
import errno
import hashlib
import os
import re
import shutil
import sqlite3
import struct
import uuid
import zipfile
import zlib

_CHUNK_BYTES = 1024 * 1024
_UNSAFE = re.compile(r"[^A-Za-z0-9_-]+")


def safe_name(value, fallback="unnamed"):
    """Filename/foldername component: alphanumerics, _ and - only. Everything
    else (separators, dots, spaces) collapses to _, so no component can carry
    a path traversal ('..') or separator into a filesystem path."""
    value = _UNSAFE.sub("_", (value or "").strip()).strip("_")
    return value or fallback


DISK_FULL = "The disk with your pits is full. Make room, then try again."
DISK_LOCKED = ("CryoPit could not write to the pits' folder. Close any of its files that are "
               "open, check that it is not locked, then try again.")
DISK_AWAY = ("CryoPit cannot find the folder with your pits. Connect its drive, or put the folder "
             "back, then try again.")
DB_IN_USE = "Another program is using the pits' database. Close it, then try again."
_FULL = {errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)}
_LOCKED = {errno.EACCES, errno.EPERM, errno.EROFS}
# The same three on Windows: disk full, access denied, open in another program.
_WINDOWS = {112: errno.ENOSPC, 5: errno.EACCES, 32: errno.EACCES}


def _errnos(exc):
    """The error numbers in an OSError. shutil.copytree tries every file, and
    then raises what went wrong as text."""
    if not isinstance(exc, shutil.Error):
        return {exc.errno}
    return {_WINDOWS.get(int(n)) if kind == "WinError" else int(n)
            for kind, n in re.findall(r"\[(Errno|WinError) (\d+)\]", str(exc))}


def _refused(exc):
    """DISK_FULL or DISK_LOCKED when that is what an OSError says, else None."""
    numbers = _errnos(exc)
    return DISK_FULL if numbers & _FULL else DISK_LOCKED if numbers & _LOCKED else None


def _write_a_little(folder):
    """Raise what the disk says to a new file in ``folder``, and leave none there. Not
    with tempfile: where Windows lets nobody write, that tries for days. (One that a
    power cut leaves goes a day later, by its name: storage_lifecycle.SCRATCH.)"""
    probe = os.path.join(folder, f".cryopit-copy-{uuid.uuid4().hex[:8]}")
    try:
        with open(probe, "xb") as fh:
            fh.write(bytes(_CHUNK_BYTES))
    finally:
        with contextlib.suppress(OSError):
            os.unlink(probe)


def disk_problem(exc, folder):
    """What to tell the person when the disk under ``folder`` did not take a
    write, or is not there any more, or another program has the database, or None
    when ``exc`` is about something else. SQLite's own words for it can be vague
    ("disk I/O error"), so then a small write asks the disk. What did not fit may
    have been cleared away by now: next to no room counts as none."""
    while exc is not None:
        if isinstance(exc, OSError):
            known = _refused(exc)
            if known:
                return known
        elif isinstance(exc, sqlite3.OperationalError):
            code = (getattr(exc, "sqlite_errorcode", None) or 0) & 0xFF
            known = {sqlite3.SQLITE_FULL: DISK_FULL, sqlite3.SQLITE_READONLY: DISK_LOCKED,
                     sqlite3.SQLITE_BUSY: DB_IN_USE, sqlite3.SQLITE_LOCKED: DB_IN_USE}.get(code)
            if known:
                return known
            try:
                _write_a_little(folder)
                if code in (sqlite3.SQLITE_IOERR, sqlite3.SQLITE_CANTOPEN) and shutil.disk_usage(folder).free < 32 << 20:
                    return DISK_FULL
            except FileNotFoundError:
                return DISK_AWAY
            except OSError as asked:        # not to be followed: exc is its context
                known = _refused(asked)
                if known:
                    return known
        exc = exc.__cause__ or exc.__context__
    return None


# What zipfile raises when a ZIP was cut short or a byte of it changed.
DAMAGED = (zipfile.BadZipFile, zlib.error, struct.error, EOFError, NotImplementedError,
           UnicodeError)


def stop_reason(exc, folder):
    """One sentence for whoever ran a command that this error stopped, or None
    when it is about nothing a person can put right. The disk can be another
    one than the pits': a USB drive, say."""
    if isinstance(exc, DAMAGED) or (isinstance(exc, OSError) and exc.errno == errno.EINVAL
                                    and not exc.filename):   # sent outside the file
        return "This ZIP is damaged or not complete. Copy it again from where it was made."
    known = disk_problem(exc, folder)
    if known == DISK_FULL:
        return "The disk is full. Make room, then try again."
    if known and getattr(exc, "filename", None):
        return (f"CryoPit may not use {exc.filename}. Close what is open in other programs, "
                "check that it is not locked, then try again.")
    if known:
        return known
    if isinstance(exc, OSError) and exc.strerror:
        return f"{exc.strerror}: {exc.filename}" if exc.filename else exc.strerror
    if isinstance(exc, sqlite3.Error):
        return f"The database cannot be read ({exc})."
    return None


# Photos and PDFs do not get smaller in a ZIP, and trying takes most of the time.
_PACKED = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".pdf")


def add_to_zip(zf, path, name):
    """Add a file to an open ZIP, compressed when that makes it smaller."""
    zf.write(path, name, zipfile.ZIP_STORED if name.lower().endswith(_PACKED)
             else zipfile.ZIP_DEFLATED)


def is_desktop_file(name):
    """A file a desktop leaves in any folder it shows: Finder's .DS_Store and
    ._name, Windows' Thumbs.db and desktop.ini; or that Office and LibreOffice
    keep beside a file while it is open. Nobody's data, so a pit folder someone
    looked into still counts as CryoPit's own."""
    return name.startswith(("._", "~$", ".~lock.")) or name.lower() in {
        ".ds_store", "thumbs.db", "ehthumbs.db", "desktop.ini"}


def sha256_file(path):
    """Hex SHA-256 of a file, read in bounded chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(_CHUNK_BYTES), b""):
            h.update(chunk)
    return h.hexdigest()


def zip_member_digest(zf, info):
    """(size, hex SHA-256) of one ZIP member, read in bounded chunks."""
    h = hashlib.sha256()
    size = 0
    with zf.open(info, "r") as src:
        for chunk in iter(lambda: src.read(_CHUNK_BYTES), b""):
            size += len(chunk)
            h.update(chunk)
    return size, h.hexdigest()
