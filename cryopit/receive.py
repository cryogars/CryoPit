"""Add from file: the pits in what someone was sent.

A pit comes as its own ZIP (transfer.py), several in one file (send.py), or in a
folder, such as a laptop's from the backup. On its way it may have been unpacked,
by Safari or by hand, zipped again, or saved twice. So whatever was picked or
dropped is looked through as names with bytes, and each pit in it is made into
its own ZIP again. transfer.py checks that one and adds it, and nothing else.

A browser sends it all as one run of bytes, in pieces, since proxies and CryoPit
limit how much one request may hold. The names come after. They are only looked
up: nothing here is ever called what a name in there says.
"""
from __future__ import annotations

import contextlib
import functools
import io
import json
import logging
import shutil
import threading
import time
import unicodedata
import uuid
import zipfile
from pathlib import Path, PurePosixPath

from . import transfer
from .backup_files import INDEX, line_of
from .config import DB_PATH, EXPORT_DIR
from .db import get_conn
from .differences import differences
from .fileutil import DAMAGED, DISK_FULL, is_desktop_file, stop_reason
from .layer_photos import filed_as, followed
from .storage_lifecycle import MaintenanceBusy, scratch
from .transfer import MANIFEST, TransferError

DEEP = 3                            # ZIPs in ZIPs that are opened
NAMES = 20_000                      # in one file or folder
SPARE = 500 * 1024 * 1024           # bytes left free on the disk with the pits
SHOWN = 8                           # differences between two versions
WAIT = 15                           # seconds for a backup to end
IDLE = 3600                         # before what was sent and left is removed
NONE = "There are no pits from CryoPit in it."

_LOG = logging.getLogger(__name__)


class _Part(io.RawIOBase):
    """A stretch of a file, as if it were a file of its own."""

    def __init__(self, path, start, size):
        super().__init__()
        self._file, self._start, self._size, self._at = open(path, "rb"), start, size, 0

    def readable(self):
        return True

    seekable = readable

    def seek(self, offset, whence=io.SEEK_SET):
        self._at = max(0, (0, self._at, self._size)[whence] + offset)
        return self._at

    def readinto(self, buffer):
        self._file.seek(self._start + self._at)
        data = self._file.read(max(0, min(len(buffer), self._size - self._at)))
        buffer[:len(data)] = data
        self._at += len(data)
        return len(data)

    def close(self):
        self._file.close()
        super().close()


class Search:
    """The pits in a ZIP or a folder: ``pits``, each {"file", "line", "made_on"};
    ``unread``, what could not be read, each {"name", "message"}; and ``deleted``,
    those its laptop had deleted."""

    def __init__(self, work: Path):
        self.pits, self.unread, self.deleted = [], [], set()
        self._work, self._count, self._bytes = Path(work), 0, 0

    def _new(self, size):
        """A file of our own to write to, when there is room for it."""
        self._bytes += size
        if self._bytes > DEEP * transfer.MAX_UNCOMPRESSED:
            raise TransferError("There is more in it than CryoPit can take at once.")
        if shutil.disk_usage(self._work).free < size + SPARE:
            raise TransferError(DISK_FULL)
        self._count += 1
        return self._work / f"{self._count}.zip"

    def tree(self, files, depth=0, whole=None, called=MANIFEST):
        """Look through {name: (size, how to open it)}. ``whole`` is the ZIP that
        these are all of, when they are, and ``called`` its name."""
        files = {name: entry for name, entry in files.items() if not _others(name)}
        homes = sorted(_folder(name) for name in files if PurePosixPath(name).name == MANIFEST)
        for home in homes:
            self._pit(files, home, whole, called)
        for name, (size, opened) in files.items():
            if name.lower().endswith(".zip") and not any(
                    name.startswith((f"{home}csv/", f"{home}figures/", f"{home}uploads/")) for home in homes):
                file = self._new(size)
                with opened() as src, open(file, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                self.zip(file, PurePosixPath(name).name, depth + 1)
            elif PurePosixPath(name).name == INDEX and size <= transfer.MAX_RECORD:
                self._index(opened)

    def zip(self, file: Path, name, depth=1):
        before = len(self.pits), len(self.unread)
        try:
            if depth > DEEP:
                raise TransferError(NONE)
            with zipfile.ZipFile(file) as zf:
                if any(info.flag_bits & 0x1 for info in zf.infolist()):
                    raise TransferError("It has a password. Unpack it, then add what was in it.")
                infos = [i for i in zf.infolist() if not i.is_dir() and transfer.safe_member(i)]
                if len(infos) > NAMES:
                    raise TransferError(NONE)
                self.tree({i.filename: (i.file_size, functools.partial(zf.open, i)) for i in infos},
                          depth, file, name)
            if before == (len(self.pits), len(self.unread)):
                raise TransferError(NONE)
        except Exception as exc:
            self._could_not(name, exc)

    def _could_not(self, name, exc):
        why = str(exc) if isinstance(exc, TransferError) else stop_reason(exc, self._work)
        if why is None:
            raise exc
        self.unread.append({"name": name, "message": why})

    def _pit(self, files, home, whole, called):
        """The pit whose record is in ``home``: a ZIP with what the record names."""
        try:
            size, opened = files[home + MANIFEST]
            if size > transfer.MAX_RECORD:
                raise transfer._changed("its record is too large")
            with opened() as fh:
                raw = fh.read()
            record = transfer.parse_record(raw)
            try:
                wanted = {str(item["path"]) for item in record["files"]}
            except (LookupError, TypeError) as exc:
                raise transfer._changed("its record is not whole") from exc
            if not whole or home or set(files) != wanted | {MANIFEST}:
                # A Mac may write an accent in a name in another way than it was.
                names = {unicodedata.normalize("NFC", name): name for name in files}
                there = {path: files[names[at]] for path in sorted(wanted)
                         if (at := unicodedata.normalize("NFC", home + path)) in names}
                if not there:
                    raise TransferError("This is only a part of the pit. Choose its whole folder.")
                whole = self._new(sum(size for size, _ in there.values()))
                with zipfile.ZipFile(whole, "w") as out:
                    out.writestr(MANIFEST, raw)
                    for path, (_, opened) in there.items():
                        with opened() as src, out.open(path, "w", force_zip64=True) as dst:
                            shutil.copyfileobj(src, dst, 1024 * 1024)
            line = line_of(record, "pit.zip", Path(whole).stat().st_size)
            if line is None:
                raise transfer._changed("its record is not whole")
            self.pits.append({"file": whole, "line": line, "made_on": str(record.get("made_on") or "")})
        except (TransferError, *DAMAGED) as exc:
            self._could_not(home.rstrip("/").rpartition("/")[2] or called, exc)

    def _index(self, opened):
        """A laptop's index says which of its pits it had deleted."""
        with contextlib.suppress(ValueError, TypeError, AttributeError, RecursionError), opened() as fh:
            for line in json.loads(fh.read()).get("pits") or []:
                if line.get("deleted") is True:
                    self.deleted.add(line.get("site_id"))

    def settle(self):
        """Each pit once, in its latest version, unless the versions are two."""
        def within(one, other):
            one, other = one["line"], other["line"]
            _, moved = followed(other["photos"], one["photos"], other["layers"], [one["layers"]])
            return (one["revisions"][-1] in other["revisions"]
                    and filed_as(one["photos"], moved) <= set(other["photos"]))
        found, kept = [p for p in self.pits if p["line"]["site_id"] not in self.deleted], []
        self.deleted &= {p["line"]["site_id"] for p in self.pits}
        for number, pit in enumerate(found):
            others = [(n, p) for n, p in enumerate(found)
                      if n != number and p["line"]["site_id"] == pit["line"]["site_id"]]
            if not any(within(pit, p) and (n < number or not within(p, pit)) for n, p in others):
                kept.append(pit)
        self.pits = sorted(kept, key=lambda p: (p["line"]["date"], p["line"]["pit_id"],
                                                len(p["line"]["revisions"])))
        return self


def _folder(name):
    """"a/b/" of "a/b/cryopit.json", and "" of "cryopit.json"."""
    return name[:-len(MANIFEST)]


def _others(name):
    """What a Mac or a PC adds to a ZIP or a folder."""
    parts = PurePosixPath(name).parts
    return "__MACOSX" in parts or any(is_desktop_file(p) or p.startswith(".") for p in parts)


def look(path, work: Path):
    """The pits in a file or folder of this computer."""
    path, search = Path(path), Search(work)
    if path.is_dir():
        found = [p for p in path.rglob("*") if p.is_file()]
        search.tree({p.relative_to(path).as_posix(): (p.stat().st_size, functools.partial(open, p, "rb"))
                     for p in found})
    elif path.is_file():
        search.zip(path, path.name)
    else:
        raise TransferError(f"There is no file {path}.")
    return search.settle()


def add(file, owner, keep=None, *, db_path=DB_PATH, export_dir=EXPORT_DIR):
    """Add one pit, and say what became of it: it was "added", "updated", or
    "already" here; "both" were changed, and then how they differ, for ``keep``
    to say which one counts; or it was "left" out. Never an error: the others
    have to go on."""
    data, give_up = Path(export_dir).resolve().parent, time.monotonic() + WAIT
    while True:
        try:
            [item] = transfer.import_transfer(file, destination_owner=owner, keep=keep,
                                              db_path=db_path, export_dir=export_dir)["items"]
            break
        except MaintenanceBusy as exc:      # a backup, or a pit another way
            if time.monotonic() > give_up:
                return {"result": "left", "message": str(exc)}
        except TransferError as exc:
            return {"result": "left", "message": str(exc)}
        except Exception as exc:
            why = stop_reason(exc, data)
            _LOG.warning("a pit was not added: %s", why or exc, exc_info=not why)
            return {"result": "left", "message": why or "CryoPit could not add it."}
    result = {"imported": "added" if item.get("was") in ("new", "resume") else "updated",
              "already": "already", "both": "both"}.get(item["result"], "left")
    return {"result": result, "message": item["message"], "photos_left_out": item["photos_left_out"],
            **(_choice(file, item["site_id"], db_path) if result == "both" else {})}


def _choice(file, site_id, db_path):
    """The two versions: when each was archived, and where they differ."""
    with zipfile.ZipFile(file) as zf:
        there = transfer.read_record(zf)["revisions"][-1]
    with contextlib.closing(get_conn(db_path)) as conn:
        when, raw = conn.execute(
            """SELECT r.created_at,r.raw_json FROM sites s
                 JOIN site_revisions r ON r.revision_id=s.current_revision_id
                WHERE s.site_id=?""", (site_id,)).fetchone()
    lines = differences(json.loads(raw), there["payload"])
    return {"here": when, "there": there["created_at"], "differs": lines[:SHOWN],
            "more": max(0, len(lines) - SHOWN)}


class _Arrival:
    def __init__(self, owner, folder):
        self.owner, self.folder, self.used = owner, folder, time.monotonic()
        self.lock, self.pits, self.said = threading.Lock(), [], {}
        self.file = Path(folder.name) / "arrived"
        self.file.touch()


class Arrivals:
    """What browsers send, each in a folder of its own on the disk with the pits,
    until its pits are added. Nobody reaches another account's."""

    def __init__(self, db_path=DB_PATH, export_dir=EXPORT_DIR):
        self._where = {"db_path": db_path, "export_dir": export_dir}
        self._data = Path(export_dir).resolve().parent
        self._lock, self._all = threading.Lock(), {}

    def open(self, owner):
        with self._lock:
            for key, arrival in list(self._all.items()):
                if time.monotonic() - arrival.used > IDLE:      # its window was closed
                    self._all.pop(key).folder.cleanup()
            key = uuid.uuid4().hex
            self._all[key] = _Arrival(owner, scratch(self._data))
        return key

    def _get(self, owner, key):
        with self._lock:
            arrival = self._all.get(key)
            if arrival is None or arrival.owner != owner:
                raise TransferError("CryoPit does not have that file any more. Choose it again.")
            arrival.used = time.monotonic()
        return arrival

    def close(self, owner, key):
        arrival = self._get(owner, key)
        with self._lock:
            self._all.pop(key, None)
        with arrival.lock:
            arrival.folder.cleanup()

    def take(self, owner, key, at, stream):
        """The next piece. One that comes again takes the place of the first try."""
        arrival = self._get(owner, key)
        with arrival.lock, open(arrival.file, "r+b") as fh:
            if fh.seek(0, io.SEEK_END) < at:
                raise TransferError("Not all of it arrived. Choose it again.")
            fh.seek(at)
            fh.truncate()
            while piece := stream.read(1024 * 1024):
                if shutil.disk_usage(self._data).free < SPARE:
                    raise TransferError(DISK_FULL)
                fh.write(piece)

    def look(self, owner, key, names):
        """The pits in what arrived. ``names`` are its files in turn, [name, size]."""
        arrival = self._get(owner, key)
        with arrival.lock:
            files, at = {}, 0
            for number, (name, size) in enumerate(names):
                if not isinstance(name, str) or not isinstance(size, int) or size < 0:
                    raise TransferError("CryoPit could not read what was chosen.")
                name = f"{number}/{name}" if name in files else name
                files[name] = (size, functools.partial(_part, arrival.file, at, size))
                at += size
            if at != arrival.file.stat().st_size or len(files) > NAMES:
                raise TransferError("Not all of it arrived. Choose it again.")
            search = Search(arrival.folder.name)
            if len(files) == 1 and next(iter(files)).lower().endswith(".zip"):
                search.zip(arrival.file, PurePosixPath(next(iter(files))).name)
            else:
                search.tree(files)
            arrival.pits = search.settle().pits
            if not arrival.pits and not search.unread and files:
                search.unread.append({"name": PurePosixPath(next(iter(files))).parts[0], "message": NONE})
            return {"pits": [_told(pit) for pit in arrival.pits], "left_out": search.unread,
                    "deleted": len(search.deleted)}

    def put(self, owner, file):
        """A pit's file that is on this computer already, as if it had arrived."""
        key = self.open(owner)
        arrival = self._get(owner, key)
        try:
            shutil.copyfile(file, arrival.file)
            return key, self.look(owner, key, [[Path(file).name, arrival.file.stat().st_size]])
        except BaseException:
            self.close(owner, key)
            raise

    def add(self, owner, key, number, keep=None):
        arrival = self._get(owner, key)
        with arrival.lock:
            if not 0 <= number < len(arrival.pits):
                raise TransferError("CryoPit does not have that file any more. Choose it again.")
            if (number, keep) in arrival.said:      # the answer got lost: the same one again
                return arrival.said[number, keep]
            pit = arrival.pits[number]
            if shutil.disk_usage(self._data).free < 2 * pit["line"]["size"] + SPARE:
                return {"result": "left", "message": DISK_FULL}
            said = add(pit["file"], owner, keep, **self._where)
            if said["result"] in ("added", "updated"):      # else nothing was done yet
                arrival.said[number, keep] = said
            return said


def _part(path, start, size):
    return io.BufferedReader(_Part(path, start, size), 1024 * 1024)


def _told(pit):
    line = pit["line"]
    return {"site_id": line["site_id"], "site": line["site"] or line["pit_id"], "date": line["date"],
            "made_on": pit["made_on"][:60]}
