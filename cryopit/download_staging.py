"""Where a file for sending is made (send.py).

It is written to ``EXPORT_DIR/.download-staging``, so that its size is not
memory CryoPit uses. It is *not* a scientific archive product: it goes an hour
after it was last asked for, or when CryoPit starts again after a kill or a
restart of the computer.
"""
from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path

from .config import EXPORT_DIR

_LOG = logging.getLogger(__name__)
DOWNLOAD_STAGING_DIRNAME = ".download-staging"
_STAGE_SUFFIX = ".zip.part"


def staging_dir(export_dir: str | os.PathLike[str] | None = None) -> Path:
    """Return the private scratch directory, creating it if needed."""
    root = Path(export_dir if export_dir is not None else EXPORT_DIR)
    path = root / DOWNLOAD_STAGING_DIRNAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def create_staged_zip_path(export_dir: str | os.PathLike[str] | None = None) -> Path:
    """Reserve a unique path for one file."""
    root = staging_dir(export_dir)
    fd, raw = tempfile.mkstemp(prefix="download-", suffix=_STAGE_SUFFIX, dir=root)
    os.close(fd)
    return Path(raw)


def cleanup_staged_zip(path: str | os.PathLike[str]) -> None:
    """Best-effort removal of one file.

    Cleanup must never turn an otherwise successful request into an error. The
    next start is the backstop if deletion itself fails. The folder stays:
    another request may be about to write its own file there.
    """
    p = Path(path)
    try:
        p.unlink(missing_ok=True)
    except OSError:
        _LOG.exception("could not remove staged download %s", p)


def sweep_staged_downloads(export_dir: str | os.PathLike[str] | None = None) -> int:
    """Remove the files left by a CryoPit that ran before.

    One CryoPit runs per data folder, so none of an earlier one can still be
    wanted when it starts. Only its own ``*.zip.part`` files are removed.
    """
    export_root = Path(export_dir if export_dir is not None else EXPORT_DIR)
    root = export_root / DOWNLOAD_STAGING_DIRNAME
    if not root.exists():
        return 0
    removed = 0
    for path in root.glob(f"*{_STAGE_SUFFIX}"):
        try:
            path.unlink()
            removed += 1
        except FileNotFoundError:
            continue
        except OSError:
            _LOG.exception("could not sweep staged download %s", path)
    try:
        root.rmdir()
    except OSError:
        pass
    return removed
