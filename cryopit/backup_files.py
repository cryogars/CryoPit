"""One computer's folder in a backup folder: its pit files and their index.

    Maria's MacBook/
      pits.json          the index: a line for each pit
      WY2027_....zip     one pit: a transfer file (transfer.py)

The ZIPs are what counts. The index says what is in them, so that nobody has to
open them all: in a cloud folder that would fetch every photograph. When a drive
was pulled out before the index was written, or while it was, the lines that are
missing are read from the ZIPs.

Such a folder can come from anywhere, so nothing in it is taken as it comes.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import time
import uuid
import zipfile
from pathlib import Path

from . import transfer
from .fileutil import DAMAGED, safe_name
from .storage_lifecycle import durable_replace, fsync_handle

INDEX = "pits.json"
FORMAT = "cryopit-backup-folder-v1"
TEMP = "~cryopit-"              # OneDrive and Dropbox leave ~names.tmp alone
MAX_JSON = 64 * 1024 * 1024     # an index, or the record in a pit's file
_PIT_FILE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_ ()-]{0,120}\.zip")    # "(1)": downloaded twice
_TEXTS = ("pit_id", "folder", "site", "location", "date", "origin", "made_by", "fingerprint")


def put(target: Path, write):
    """Write a file so that it is there whole or not at all, and on the drive
    itself when this returns: a stick is pulled out as soon as Home says so."""
    temp = target.with_name(f"{TEMP}{uuid.uuid4().hex[:10]}.tmp")
    try:
        with open(temp, "wb") as fh:
            write(fh)
            fh.flush()
            try:
                import fcntl
                fcntl.fcntl(fh.fileno(), fcntl.F_FULLFSYNC)     # a Mac's fsync stops short of that
            except (ImportError, AttributeError, OSError):
                fsync_handle(fh)
        for wait in (0.2, 0.5, 1, 2, None):
            try:
                durable_replace(temp, target)
                return
            except PermissionError:     # Windows: a cloud service or a virus scanner has it open
                if wait is None:
                    raise
                time.sleep(wait)
    finally:
        with contextlib.suppress(OSError):
            temp.unlink(missing_ok=True)


def put_json(target: Path, data):
    text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    put(target, lambda fh: fh.write(text.encode("utf-8")))


class Unread(OSError):
    """An index that is there and cannot be read now. In a cloud folder it can
    be with the service only, and this computer offline."""


def read_json(path):
    """The JSON object in a file, or None when it is missing or damaged."""
    with contextlib.suppress(Unread):
        return _json(path)
    return None


def _json(path):
    try:
        if os.stat(path).st_size <= MAX_JSON:
            data = json.loads(Path(path).read_text("utf-8"))
            return data if isinstance(data, dict) else None
    except OSError as exc:
        raise Unread(exc.errno, exc.strerror, str(path)) from exc
    except (ValueError, RecursionError):
        pass
    return None


def _line(raw):
    """One pit's line, or None when it is not a proper one."""
    try:
        line = {
            "site_id": str(uuid.UUID(raw["site_id"])),
            "revisions": [str(uuid.UUID(r)) for r in raw["revisions"]],
            "photos": [(str(kind), str(digest), top, bottom)
                       for kind, digest, top, bottom in raw["photos"]],
            "file": str(raw["file"]), "size": int(raw["size"]),
            "payload": int(raw["payload"]), "deleted": raw.get("deleted") is True,
            **{name: str(raw.get(name) or "")[:300] for name in _TEXTS},
        }
        json.dumps(line, ensure_ascii=False).encode("utf-8")    # half a character is not text
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    proper = (line["revisions"] and line["pit_id"]
              and (_PIT_FILE.fullmatch(line["file"]) or line["file"] == transfer.MANIFEST)
              and safe_name(line["folder"], "") == line["folder"] != ""
              and all(isinstance(cm, (int, float, type(None)))
                      for photo in line["photos"] for cm in photo[2:]))
    return line if proper else None


def line_from_zip(path):
    """The same line, read from the pit's file itself. Safari and Windows unpack
    a ZIP that came by email: then it is the manifest in the pit's folder."""
    path = Path(path)
    unpacked = path.name == transfer.MANIFEST

    def member(name):
        file = path.parent / name
        if (file.stat().st_size if unpacked else zf.getinfo(name).file_size) > MAX_JSON:
            raise ValueError("too large")
        return json.loads(file.read_bytes() if unpacked else zf.read(name))
    try:
        with contextlib.nullcontext() if unpacked else zipfile.ZipFile(path) as zf:
            manifest = member(transfer.MANIFEST)
            [pit] = manifest["pits"]
            record = member(f"pits/{uuid.UUID(pit['site_id'])}/record.json")    # not a path it names
        meta = record["revisions"][-1]["payload"]["meta"]
        return _line({
            "site_id": record["site_id"], "pit_id": record["pit_id"],
            "folder": record["export_folder"],
            "site": meta.get("site"), "location": meta.get("location"), "date": meta.get("date"),
            "revisions": [r["revision_id"] for r in record["revisions"]],
            "photos": [(a["category"], a["sha256"], a["top_cm"], a["bottom_cm"])
                       for a in record["attachments"]],
            "origin": record["revisions"][0]["source_installation_id"],
            "made_by": manifest["source_installation_id"], "payload": manifest["payload_version"],
            "file": path.name, "size": sum(int(f["size"]) for f in manifest["files"]) if unpacked
            else path.stat().st_size,
        })
    except (*DAMAGED, OSError, KeyError, TypeError, ValueError, AttributeError, RecursionError):
        return None


def fetch(file: Path, here: Path):
    """Copy a pit's file to this computer. An unpacked one is a ZIP again there."""
    if file.name != transfer.MANIFEST:
        shutil.copyfile(file, here)
        return
    declared = (_json(file) or {}).get("files")
    names = {f.get("path") for f in declared if isinstance(f, dict)} if isinstance(declared, list) else set()
    with zipfile.ZipFile(here, "w", strict_timestamps=False) as zf:
        for path in file.parent.rglob("*"):         # not what a Mac adds, such as .DS_Store
            name = path.relative_to(file.parent).as_posix()
            if name in names | {transfer.MANIFEST} and path.is_file():
                zf.write(path, name)


def as_record(line):
    """A line the way transfer.compare() takes a pit."""
    return {"site_id": line["site_id"], "pit_id": line["pit_id"], "export_folder": line["folder"],
            "revisions": [{"revision_id": r} for r in line["revisions"]],
            "attachments": [{"category": kind, "sha256": digest, "top_cm": top, "bottom_cm": bottom}
                            for kind, digest, top, bottom in line["photos"]]}


def file_name(line, lines):
    """What a pit's file is called: as its folder, and short enough for Windows."""
    taken = {other["file"].lower() for other in lines.values() if other["site_id"] != line["site_id"]}
    stem, number = line["folder"][:80], 2
    name = f"{stem}.zip"
    while name.lower() in taken:
        name, number = f"{stem} {number}.zip", number + 1
    # Only capitals changed: most disks have one file for both names, so the old
    # one stays. Removing it would remove the new copy.
    old = lines[line["site_id"]]["file"] if line["site_id"] in lines else ""
    return old if old.lower() == name.lower() else name


def write_index(folder: Path, writer, installation, lines, version):
    newest_first = sorted(lines.values(), key=lambda n: (n["date"], n["pit_id"]), reverse=True)
    put_json(folder / INDEX, {
        "format": FORMAT, "cryopit": version, "writer": writer, "installation": installation,
        "pits": [{k: v for k, v in line.items() if k != "here"} for line in newest_first]})


class Reader:
    """Reads computers' folders, and remembers what it read until they change."""

    def __init__(self):
        self._known = {}        # folder -> (what it looked like, what it holds)

    def forget(self, folder):
        self._known.pop(str(folder), None)

    def keep_only(self, folders):
        for folder in self._known.keys() - {str(f) for f in folders}:
            self.forget(folder)

    def read(self, folder):
        """{"writer", "installation", "pits": {site_id: line}, "strays": [line],
        "whole": the index was right}, or None when it is not a computer's
        folder. ``here`` in a line says its file has arrived. Strays are files
        that a newer one took the place of. Raises Unread, and asks again the
        next time."""
        folder, files, index = Path(folder), {}, None
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name in (INDEX, transfer.MANIFEST) or _PIT_FILE.fullmatch(entry.name):
                        look = entry.stat()
                        if entry.name == INDEX:
                            index = (look.st_size, look.st_mtime_ns)
                        else:
                            files[entry.name] = (look.st_size, look.st_mtime_ns)
        except OSError:
            return None
        look = (index, tuple(sorted(files.items())))
        known = self._known.get(str(folder))
        if known is None or known[0] != look:
            known = self._known[str(folder)] = (look, self._holds(folder, files, index))
        return known[1]

    @staticmethod
    def _holds(folder, files, index):
        data = _json(folder / INDEX) if index else None
        if data is not None and data.get("format") != FORMAT:
            return None                 # a newer CryoPit's, or somebody else's
        whole, data = data is not None, data or {}
        pits, strays = {}, []

        def hold(line, here):
            """The latest file of a pit counts. One it took the place of is a stray."""
            other = pits.get(line["site_id"])
            if other and len(other["revisions"]) >= len(line["revisions"]):
                strays.append(line)
                return
            if other and other["here"]:
                strays.append(other)
            pits[line["site_id"]] = {**line, "here": here}

        rows = data.get("pits")
        for line in filter(None, map(_line, rows if isinstance(rows, list) else [])):
            size = files.pop(line["file"], (None,))[0]
            newer = line_from_zip(folder / line["file"]) if size not in (None, line["size"]) else None
            whole = whole and not newer
            hold(newer or line, bool(newer) or size == line["size"])
        for name in sorted(files):
            line = line_from_zip(folder / name)
            if line:
                whole = False
                hold(line, True)
        if not data and not pits:
            return None
        return {"writer": str(data.get("writer") or ""), "installation": str(data.get("installation") or ""),
                "pits": pits, "strays": strays, "whole": whole}
