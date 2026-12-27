"""Send a copy: pits in one file that goes with an email.

    Ben's MacBook 3 pits 2026-12-26.zip
      Read me.txt
      WY2027_Ridge_20261224.zip       each pit's own file (transfer.py)
      WY2027_Skyway_20261225.zip
      ...

Each pit's ZIP goes in as it is, so that it stays whole: it can be passed on,
opened or added by itself. The Read me says what the file is to someone who does
not expect it. It is also why a single pit gets a file around it: Safari unpacks
what it downloads, and then a ZIP is left to choose, not a folder of loose files.

Whoever gets it adds the pits with Add from file on Home (receive.py).
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import shutil
import threading
import time
import uuid
import zipfile
from datetime import date
from pathlib import Path

from . import transfer
from .attachment_storage import target_relpath
from .config import DB_PATH, DEV_USER, EXPORT_DIR
from .db import get_conn
from .download_staging import cleanup_staged_zip, create_staged_zip_path
from .fileutil import DAMAGED, DISK_FULL, disk_problem, stop_reason
from .revisions import ensure_installation_id
from .storage_lifecycle import durable_replace, scratch, scratch_file
from .transfer import TransferError

IDLE = 3600                         # seconds before a file nobody came for is removed
EVERYONE = object()                 # in place of an owner: every account's pits, for the command line only

_LOG = logging.getLogger(__name__)

READ_ME = """Snow pits from CryoPit

Each ZIP in here is one pit: its measurements as CSV files, its figures and its
photographs. It opens on any computer.

To add the pits to your CryoPit, open it, press Add from file at the top right and
choose the file you got. There is no need to unpack it.
"""


def _pits(conn, owner, export_dir):
    """The pits there are to send, by date, and what a copy of each would hold. One
    that is not finished has none. The marks change when the copy would: ``mark``
    with its photographs, ``bare`` without them."""
    everyone = owner is EVERYONE
    pits = {r[0]: {"site_id": r[0], "site": r[1] or r[2], "date": r[3] or "", "folder": r[4], "holds": [r[5]],
                   "owner": r[6], "photos": 0, "photo_bytes": 0, "last_photo": ""}
            for r in conn.execute(
                """SELECT site_id,site,pit_id,date,export_folder,current_revision_id,owner FROM sites
                    WHERE (? OR owner=?) AND export_folder IS NOT NULL AND pending_export_folder IS NULL
                    ORDER BY date,pit_id""", (everyone, None if everyone else owner))}
    photos = conn.execute("""SELECT site_id,uploaded_at,sha256,category,top_cm,bottom_cm,filename
                               FROM attachments WHERE pending_delete=0 ORDER BY attachment_id""")
    for site_id, added_at, digest, *place in photos:
        if site_id in pits:
            pit = pits[site_id]
            pit["last_photo"] = max(pit["last_photo"], added_at or "")
            with contextlib.suppress(OSError):      # its file is gone: it does not go along
                pit["photo_bytes"] += os.stat(Path(export_dir) / pit["folder"] / target_relpath(*place)).st_size
                pit["photos"] += 1
                pit["holds"].append([digest, *place[:3]])
    for pit in pits.values():
        pit["bare"], pit["mark"] = (hashlib.sha256(json.dumps(holds).encode()).hexdigest()[:16]
                                    for holds in (pit["holds"][:1], pit["holds"]))
    return pits


def overview(owner, *, db_path=DB_PATH, export_dir=EXPORT_DIR):
    """Each pit there is to send: how many photographs it has, and the bytes of those
    and of the rest. ``sent`` is when it last went, if it has not changed since, and
    ``whole`` is True when all of it did, photographs too. ``received`` is True for
    one that someone else sent, and that nobody here has added to."""
    with contextlib.closing(get_conn(db_path)) as conn:
        pits = _pits(conn, owner, export_dir)
        came = dict(conn.execute(
            """SELECT site_id,imported_at FROM site_revisions
                WHERE revision_id IN (SELECT current_revision_id FROM sites)
                  AND imported_at IS NOT NULL AND source_installation_id<>?""",
            (ensure_installation_id(conn),)))
        went = {r[0]: r[1:] for r in conn.execute(
            "SELECT site_id,mark,strftime('%Y-%m-%dT%H:%M:%SZ',sent_at) FROM sent_pits")}
    for site_id, pit in pits.items():
        mark, at = went.get(site_id, (None, None))
        pit.update(sent=at if mark in (pit["mark"], pit["bare"]) else None, whole=mark == pit["mark"],
                   received=site_id in came and pit["last_photo"] <= came[site_id], bytes=0)
        for part in ("csv", "figures"):
            with contextlib.suppress(OSError), os.scandir(Path(export_dir) / pit["folder"] / part) as files:
                pit["bytes"] += sum(entry.stat().st_size for entry in files if entry.is_file())
    return [{k: pit[k] for k in ("site_id", "photos", "photo_bytes", "bytes", "sent", "whole", "received")}
            for pit in pits.values()]


class Parcel:
    """The file, made a pit at a time: a pit can have hundreds of photographs."""

    def __init__(self, output, site_ids=None, *, owner=DEV_USER, photos=True, made_on="",
                 db_path=DB_PATH, export_dir=EXPORT_DIR, gate=contextlib.nullcontext):
        with contextlib.closing(get_conn(db_path)) as conn:
            here = _pits(conn, owner, export_dir)
        pits = list(here.values())
        if site_ids is not None:
            pits = sorted((here.get(s) or {"site_id": s, "site": "", "date": "", "folder": ""}
                           for s in dict.fromkeys(site_ids)), key=lambda p: p["date"])
        if not pits:
            raise TransferError(f"There are no archived pits{'' if owner is EVERYONE else f' of {owner}'} here.")
        self.output, self.pits, self.inside, self.left_out, self._tried = Path(output), pits, [], [], set()
        self._owner, self._made_on, self._data = owner, made_on, Path(export_dir).resolve().parent
        self._how = {"photos": photos, "made_on": made_on, "replaces": set(),
                     "db_path": db_path, "export_dir": export_dir, "gate": gate}

    def add(self, number):
        """Put one pit in. What stops it is noted, and stops no other. A browser asks
        again when the answer got lost: it goes in once."""
        if number in self._tried:
            return
        pit = self.pits[number]
        # A pit asked for by its ID may be another person's: only the name of who asks counts.
        owner = pit.get("owner", DEV_USER) if self._owner is EVERYONE else self._owner
        try:
            with scratch(self._data) as tmp:
                made = Path(tmp) / "pit.zip"
                transfer.create_transfer(made, pit["site_id"], owner=owner, **self._how)
                if shutil.disk_usage(self.output.parent).free < made.stat().st_size:
                    raise TransferError(DISK_FULL)
                # Opened here: ZipFile empties a file that it may not open just then.
                with open(self.output, "r+b" if self.output.exists() else "w+b") as fh, \
                        zipfile.ZipFile(fh, "a", strict_timestamps=False) as whole:
                    if not whole.namelist():
                        whole.writestr("Read me.txt", READ_ME.replace("\n", "\r\n"))
                    whole.write(made, f"{pit['folder']}.zip")   # stored: it is a ZIP already
        except Exception as exc:
            why = str(exc) if isinstance(exc, TransferError) else (
                disk_problem(exc, self._data) or stop_reason(exc, self._data))
            if why is None:
                _LOG.warning("a pit could not be sent", exc_info=True)
                why = "CryoPit could not copy it."
            self.left_out.append({"site_id": pit["site_id"], "site": pit["site"] or "A pit",
                                  "date": pit["date"], "message": why})
        else:
            self.inside.append(pit)
        self._tried.add(number)

    def finish(self):
        """{"name", "size", "pits": those in it, "left_out": the others, and why}"""
        if not self.inside:
            first, *others = dict.fromkeys(pit["message"] for pit in self.left_out)
            raise TransferError(first if not others else
                                f"None of these {len(self.left_out)} pits could be copied. The first: {first}")
        try:                # a disk that filled up just then left half a file
            with zipfile.ZipFile(self.output) as whole:
                complete = len(whole.namelist()) == len(self.inside) + 1    # with the Read me
        except DAMAGED:
            complete = False
        if not complete:
            raise TransferError(DISK_FULL)
        count = f"{len(self.inside)} pit{'' if len(self.inside) == 1 else 's'}"
        return {"name": f"{self._made_on or 'CryoPit'} {count} {date.today().isoformat()}.zip",
                "size": self.output.stat().st_size,
                "pits": [pit["site_id"] for pit in self.inside], "left_out": self.left_out}

    def sent(self):
        """Note that it is on its way. Photographs that went before have gone, also
        when this time they did not."""
        with contextlib.closing(get_conn(self._how["db_path"])) as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.executemany(
                """INSERT OR REPLACE INTO sent_pits(site_id,mark) SELECT site_id,:now FROM sites
                    WHERE site_id=:site_id AND (:now=:mark OR NOT EXISTS
                          (SELECT 1 FROM sent_pits WHERE site_id=:site_id AND mark=:mark))""",
                [{**pit, "now": pit["mark" if self._how["photos"] else "bare"]} for pit in self.inside])
            conn.execute("COMMIT")


def write(output, site_ids=None, **how):
    """The whole file at once, for the command line."""
    output = Path(output).resolve()
    temp = scratch_file(output.parent, ".zip")
    try:
        parcel = Parcel(temp, site_ids, **how)
        for number in range(len(parcel.pits)):
            parcel.add(number)
        made = parcel.finish()
        durable_replace(temp, output)
        return made
    finally:
        temp.unlink(missing_ok=True)


class Outbox:
    """The files that browsers have made. Each stays for an hour: Safari asks for
    one again to share it. Nobody reaches another account's."""

    def __init__(self):
        self._lock, self._all = threading.Lock(), {}

    def open(self, owner, site_ids, **how):
        path = create_staged_zip_path()
        try:
            parcel = Parcel(path, site_ids, owner=owner, **how)
        except BaseException:
            cleanup_staged_zip(path)
            raise
        key = uuid.uuid4().hex
        with self._lock:
            for old, entry in list(self._all.items()):
                if time.monotonic() - entry["used"] > IDLE:
                    cleanup_staged_zip(self._all.pop(old)["parcel"].output)
            self._all[key] = {"owner": owner, "parcel": parcel, "made": None,
                              "used": time.monotonic(), "lock": threading.Lock()}
        return {"id": key, "of": len(parcel.pits)}

    def _get(self, owner, key):
        with self._lock:
            entry = self._all.get(key)
            if not entry or entry["owner"] != owner:
                raise TransferError("CryoPit does not have that file any more. Make it again.")
            entry["used"] = time.monotonic()
        return entry

    def add(self, owner, key, number):
        entry = self._get(owner, key)
        with entry["lock"]:
            if entry["made"] or not 0 <= number < len(entry["parcel"].pits):
                raise TransferError("CryoPit does not have that file any more. Make it again.")
            entry["parcel"].add(number)

    def finish(self, owner, key):
        entry = self._get(owner, key)
        with entry["lock"]:
            entry["made"] = entry["made"] or entry["parcel"].finish()
            return entry["made"]

    def find(self, owner, key):
        """(the file, its name)"""
        entry = self._get(owner, key)
        if not entry["made"] or not entry["parcel"].output.is_file():
            raise TransferError("CryoPit does not have that file any more. Make it again.")
        return entry["parcel"].output, entry["made"]["name"]

    def sent(self, owner, key):
        """The browser took it, or passed it on."""
        entry = self._get(owner, key)
        if entry["made"]:
            entry["parcel"].sent()

    def drop(self, owner, key):
        """Someone pressed Stop or Cancel."""
        entry = self._get(owner, key)
        with self._lock:
            self._all.pop(key, None)
        with entry["lock"]:
            cleanup_staged_zip(entry["parcel"].output)
