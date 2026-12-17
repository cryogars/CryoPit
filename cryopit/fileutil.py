"""Small file helpers shared by archiving, attachments, backup and transfer.

Standard library only, so any module can import it without an import cycle.
"""
import hashlib
import re

_CHUNK_BYTES = 1024 * 1024
_UNSAFE = re.compile(r"[^A-Za-z0-9_-]+")


def safe_name(value, fallback="unnamed"):
    """Filename/foldername component: alphanumerics, _ and - only. Everything
    else (separators, dots, spaces) collapses to _, so no component can carry
    a path traversal ('..') or separator into a filesystem path."""
    value = _UNSAFE.sub("_", (value or "").strip()).strip("_")
    return value or fallback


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
