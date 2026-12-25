"""Small file helpers shared by archiving, attachments, backup and transfer.

Standard library only, so any module can import it without an import cycle.
"""
import errno
import hashlib
import re
import sqlite3
import tempfile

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
_FULL = {errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)}
_LOCKED = {errno.EACCES, errno.EPERM, errno.EROFS}


def disk_problem(exc, folder):
    """What to tell the person when the disk under ``folder`` did not take a
    write, or None when ``exc`` is about something else. SQLite's own words for
    it are vague ("disk I/O error"), so then a small write asks the disk."""
    while exc is not None:
        if isinstance(exc, OSError):
            if exc.errno in _FULL:
                return DISK_FULL
            if exc.errno in _LOCKED:
                return DISK_LOCKED
        elif isinstance(exc, sqlite3.OperationalError):
            try:
                with tempfile.TemporaryFile(dir=folder) as probe:
                    probe.write(bytes(_CHUNK_BYTES))
            except OSError as asked:
                exc = asked
                continue
        exc = exc.__cause__ or exc.__context__
    return None


def is_desktop_file(name):
    """A file a desktop leaves in any folder it shows: Finder's .DS_Store and
    ._name, Windows' Thumbs.db and desktop.ini. Nobody's data, so a pit folder
    someone looked into still counts as CryoPit's own."""
    return name.startswith("._") or name.lower() in {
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
