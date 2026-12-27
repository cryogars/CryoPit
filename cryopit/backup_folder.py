"""The backup folder: a copy of every pit, kept by itself where a person chose.

On Home a place is chosen once: a USB drive, or a folder that iCloud Drive,
OneDrive or Dropbox keeps in step. From then on CryoPit keeps this in it:

    CryoPit backup/
      Read me.txt
      Maria's MacBook/       a folder for each computer, which only that one writes
        pits.json            what is in it (backup_files.py)
        WY2027_....zip       one pit (transfer.py)

With a file for each pit, a change copies one pit and not all of them. The same
files bring the pits back to a new laptop, and put those of several together: a
computer that sees the folder offers what it does not have, and transfer.py adds
it, which replaces nothing here but an older version of the same pit.

What keeps the copies safe:

- a file gets its name when it is whole, on the drive and read back;
- a computer writes only in the folder with its own mark, so another drive with
  the same name or letter stays as it is;
- a version of a pit that is not known here is never replaced. Then this
  computer starts another folder beside it;
- a copy goes only when its pit is deleted for good here.

One thread does all the work, because a drive can be slow, or gone. Requests
read the last status() and leave word of what is wanted.

With Back up automatically off nothing is copied by itself: a stick plugged in
for something else is only looked at. Choosing a place makes a copy, and so does
Back up now.
"""
from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import logging
import os
import re
import shutil
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, backup_places, transfer
from .backup_files import (TEMP, Reader, Unread, as_record, file_name, line_from_zip, put,
                           put_json, read_json, write_index)
from .config import DATA_DIR, DB_PATH, DEV_USER, EXPORT_DIR
from .db import get_conn
from .fileutil import DISK_FULL, disk_problem, sha256_file, stop_reason
from .revisions import PAYLOAD_VERSION, ensure_installation_id
from .storage_lifecycle import MaintenanceBusy, fsync_directory, scratch

FOLDER = "CryoPit backup"
# When two laptops make it before they see each other's, a cloud service can keep both.
TWIN = re.compile(rf"{FOLDER}( \(.+\)| \d)?")      # "CryoPit backup (1)"
SETTINGS = "backup.json"        # in the data folder: the place, and what is safe there

LOOK = 3                        # seconds between looks at which drives are connected
ROUND = 60                      # and between rounds when nothing seems to have changed
SETTLE = 3                      # a change waits for the next: photographs come one by one
AGAIN = 300                     # before a pit that could not be copied is tried again
GOING = 2                       # how long a drive that was pulled out can still seem to be there
SPARE = 20 * 1024 * 1024        # bytes left free on a drive

_LOG = logging.getLogger(__name__)

READ_ME = f"""{FOLDER}

CryoPit keeps a copy of every snow pit here. Each computer has a folder, with
one ZIP for each pit: its measurements, CSV files, figures and photographs. A
ZIP opens on any computer, with or without CryoPit.

To bring pits back, or to put the pits of several computers together: open
CryoPit, press the backup button at the top right, choose the place this folder
is in, and press Add.

Did someone send you pits by email? Press Add from file, beside it, instead.

Please leave the files in here as they are. A computer's folder may be renamed.
"""
UNREAD = "Its copy could not be read. Try again."
NOTHING = (None, [], "", False)   # what a computer that is not there any more offers


class PlaceError(RuntimeError):
    """Why something cannot be done with a place, in the user's words."""


def _source(folder):
    """What the page calls a computer's folder."""
    return hashlib.sha256(str(folder).encode()).hexdigest()[:16]


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class BackupFolder:
    """What one CryoPit keeps in the backup folder, and what it finds there."""

    def __init__(self, *, data_dir=DATA_DIR, db_path=DB_PATH, export_dir=EXPORT_DIR, owner=DEV_USER):
        self.data, self.db, self.exports = Path(data_dir), Path(db_path), Path(export_dir)
        self.owner = owner
        self._reader = Reader()
        self._lock = threading.RLock()      # everything below, between the thread and the requests
        self._bell = threading.Event()
        self._due = 0.0                     # when to copy what changed; None when nothing did
        self._on_it = False                 # that time came, and it is not copied yet
        self._asked = False                 # someone wants a copy now; when not auto, only that counts
        self._trouble = None                # when not auto: why the last copy stopped, until the next
        self._last, self._drives = 0.0, None    # the last round, and the drives there were
        self._wishes = []                   # the sources someone pressed Add for
        self._saves = 0                     # how often something was saved or added here
        self._failed = {}                   # site_id -> (what was tried, why, when)
        self._sources, self._offers, self._both = [], {}, {}
        self._adding = self._added = None
        saved = read_json(self.data / SETTINGS) or {}
        place = saved.get("place")
        self._settings = {"writer": str(saved.get("writer") or uuid.uuid4()),
                          "place": place if isinstance(place, dict) else None,
                          "auto": saved.get("auto") is not False,
                          "folder": str(saved.get("folder") or ""),
                          "saved": dict(saved.get("saved") or {}),      # site_id -> fingerprint
                          "saved_at": saved.get("saved_at"),
                          "hidden": dict(saved.get("hidden") or {})}    # site_id -> revision
        self._status = {"state": "starting" if place else "off", "pits": 0, "waiting": 0}

    @property
    def auto(self):
        """Whether what changed is copied by itself, whenever the place is there."""
        return self._settings["auto"]

    # -- What requests ask for ------------------------------------------------

    def status(self):
        """How things stand, from memory: no request waits for a drive."""
        with self._lock:
            about_to = self._status["state"] == "done" and (
                self._asked or self.auto and (self._on_it or self._due is not None))
            return {**self._status, **({"state": "copying"} if about_to else {}), "auto": self.auto,
                    "place": self._settings["place"], "saved_at": self._settings["saved_at"],
                    "sources": list(self._sources), "wishes": list(self._wishes),
                    "adding": dict(self._adding) if self._adding else None, "added": self._added}

    def places(self):
        """The places there are to choose from, the chosen one always among
        them. Another drive that has its path now is not it."""
        found = [{**p, "chosen": False, "connected": True}
                 for p in backup_places.drives() + backup_places.clouds() if p["writable"]]
        with self._lock:
            chosen, state = self._settings["place"], self._status["state"]
        if chosen:
            connected = state not in ("away", "strange")
            same = [p for p in found if p["path"] == chosen["path"] and connected]
            if same:
                same[0]["chosen"] = True
            else:
                found.insert(0, {**chosen, "chosen": True, "connected": connected})
        return found

    def choose(self, path):
        """Keep the copies at this place from now on, or nowhere (None)."""
        if path is None:
            with self._lock:
                self._settings["place"], self._asked = None, False
                self._status = {"state": "off", "pits": self._status["pits"], "waiting": 0}
                self._save_settings()
            return self._ring()
        place = self._usable(path)
        try:
            folder = self._my_folder(place) or self._new_folder(place)
            lines = (self._reader.read(folder) or {"pits": {}})["pits"]
        except OSError as exc:
            raise PlaceError(self._why(exc, place)) from exc
        with self._lock:
            self._settings.update(place=place, folder=folder.name,
                                  saved={s: line["fingerprint"] for s, line in lines.items()})
            self._failed.clear()
            self._asked = True
            self._status = {"state": "copying", "pits": self._status["pits"], "waiting": 0}
            self._save_settings()
        self._ring()

    def automatic(self, on):
        """Copy by itself from now on, or only when someone presses Back up now."""
        with self._lock:
            self._settings["auto"] = on
            self._failed.clear()
            self._save_settings()
        self._ring()

    def now(self):
        """Copy what changed, because someone pressed Back up now."""
        with self._lock:
            if not self._settings["place"]:
                raise PlaceError("Choose a place first.")
            self._failed.clear()
            self._asked = True
            self._status = {**self._status, "state": "copying", "message": None}
        self._ring()

    def add(self, source):
        """Add the pits a computer's folder has and this one does not."""
        with self._lock:
            if source not in self._offers or not self._offers[source][1]:
                raise PlaceError("Those pits are not there any more. Is the drive connected?")
            if source not in self._wishes:
                self._wishes.append(source)
        self._ring()

    def file_of(self, source, site_id):
        """The copy of a pit that was changed here and on that computer."""
        with self._lock:
            path = self._both.get((source, site_id))
        if path is None:
            raise PlaceError("That copy is not there any more. Is the drive connected?")
        return path

    def hide(self, source):
        """Leave a computer's pits out of Home until it has something newer."""
        with self._lock:
            for line in self._offers.get(source, NOTHING)[1]:
                self._settings["hidden"][line["site_id"]] = line["revisions"][-1]
            self._sources = [{**s, "hidden": s["hidden"] or s["id"] == source} for s in self._sources]
            self._save_settings()

    def changed(self):
        """A pit or a photograph was saved or deleted. That can be what a pit that
        was not copied needed, so each is tried again."""
        with self._lock:
            self._saves += 1
            self._due = time.monotonic() + SETTLE
        self._bell.set()

    def _ring(self):
        with self._lock:
            self._due = 0.0     # at once
        self._bell.set()

    # -- The thread -----------------------------------------------------------

    def start(self):
        self._bell.set()
        threading.Thread(target=self._run, name="backup-folder", daemon=True).start()

    def _run(self):
        while True:
            self._bell.wait(LOOK)
            self._bell.clear()
            self._quietly(self._look)

    def _look(self):
        """A round when something is due, a drive came or went, or a minute passed."""
        here = [d["path"] for d in backup_places.drives()]
        due = self._due is not None and time.monotonic() >= self._due
        if due or here != self._drives or time.monotonic() - self._last >= ROUND:
            self.round()
            self._last, self._drives = time.monotonic(), here
        elif self._due is not None:
            self._quietly(self._count)

    def round(self):
        """Do what was asked for, copy what changed, see what others have."""
        with self._lock:
            self._on_it, self._due = self._due is not None, None
        self._quietly(self._add_wished)
        self._quietly(self._copy_changed)
        self._on_it = False
        self._quietly(self._look_around)

    def _quietly(self, step):
        """One step going wrong must not end the thread, nor go unseen."""
        try:
            step()
        except Exception as exc:
            _LOG.exception("backup folder: %s failed", step.__name__)
            with self._lock:
                self._status = {**self._status, "state": "problem", "message": stop_reason(
                    exc, self.data) or f"The backup could not go on. {self._again()}"}

    def _again(self):
        return "CryoPit tries again." if self.auto else "Press Back up now to try again."

    # -- What is here ---------------------------------------------------------

    def _read_pits(self):
        """(pits, deleted, forgotten): every pit here, with its versions, its
        photographs, and a fingerprint that changes when its copy would."""
        with contextlib.closing(get_conn(str(self.db))) as conn:
            pits = {r[0]: {"pit_id": r[1], "site": r[2], "date": r[3], "folder": r[4] or r[5],
                           "revisions": [], "photos": set(), "files": []}
                    for r in conn.execute(
                        """SELECT site_id,pit_id,site,date,export_folder,pending_export_folder
                             FROM sites WHERE owner=? ORDER BY date DESC,pit_id""", (self.owner,))}
            for site_id, revision in conn.execute(
                    "SELECT site_id,revision_id FROM site_revisions ORDER BY site_id,revision_number"):
                if site_id in pits:
                    pits[site_id]["revisions"].append(revision)
            for site_id, status, *photo in conn.execute(
                    """SELECT site_id,COALESCE(storage_status,'stored'),category,sha256,top_cm,
                              bottom_cm,filename
                         FROM attachments WHERE pending_delete=0 ORDER BY attachment_id"""):
                if site_id in pits:
                    pits[site_id]["files"].append(photo)
                    if status == "stored":
                        pits[site_id]["photos"].add(tuple(photo[:4]))
            for site_id, *upload in conn.execute(
                    "SELECT site_id,queue_id,status FROM attachment_uploads ORDER BY queue_id"):
                if site_id in pits:
                    pits[site_id]["files"].append(upload)
            deleted = {r[0] for r in conn.execute("SELECT site_id FROM deleted_pits")}
            forgotten = {r[0] for r in conn.execute("SELECT site_id FROM forgotten_pits")}
            self._me = ensure_installation_id(conn)
        for site_id, pit in pits.items():
            pit["again"] = site_id in forgotten     # deleted for good, and added again since
            pit["fingerprint"] = hashlib.sha256(json.dumps(
                [transfer.FORMAT, pit["folder"], pit["revisions"][-1:], pit.pop("files")]
            ).encode()).hexdigest()[:20]
        return pits, deleted, forgotten - set(pits) - deleted

    def _waiting(self, pits):
        saved = self._settings["saved"]
        return [s for s, pit in pits.items() if saved.get(s) != pit["fingerprint"]]

    def _count(self):
        """How many pits wait for the next copy, without a look at the drive."""
        pits = self._read_pits()[0]
        with self._lock:
            self._status.update(pits=len(pits), waiting=len(self._waiting(pits)))

    # -- Folders at a place ---------------------------------------------------

    def _usable(self, path):
        """The place someone chose, or why it cannot be one."""
        path = Path(str(path))
        if not path.is_absolute() or not path.is_dir():
            raise PlaceError("That folder is not there any more.")
        for folder in (path, path.parent):      # the backup itself was picked, or a folder in it
            if TWIN.fullmatch(folder.name):
                path = folder.parent
        real, data = Path(os.path.realpath(path)), Path(os.path.realpath(self.data))
        if data in (real, *real.parents):
            raise PlaceError("Choose a place outside CryoPit-data. A copy in there is lost with it.")
        place = backup_places.describe(path)
        if place["kind"] == "folder" and os.stat(path).st_dev != os.stat(self.data).st_dev:
            place["kind"] = "disk"      # another disk of this computer
        return place

    @staticmethod
    def _folders(path):
        try:
            with os.scandir(path) as entries:
                return sorted(Path(e.path) for e in entries
                              if not e.name.startswith((".", "~")) and e.is_dir())
        except OSError:
            return []

    def _backups(self, place):
        root = Path(place["path"])
        backups = [root / FOLDER]
        if place["kind"] == "cloud":        # on a drive there is one, and nothing else is looked at
            backups += [f for f in self._folders(root) if f.name != FOLDER and TWIN.fullmatch(f.name)]
        return backups

    def _computers(self, place):
        """The computers' folders at a place."""
        return [computer for backup in self._backups(place) for computer in self._folders(backup)]

    def _my_folder(self, place):
        """This computer's own folder at a place, or None. Its mark is in the
        index; when that is damaged, the pits' files say who made them."""
        base, name, unread = Path(place["path"]) / FOLDER, self._settings["folder"], None
        for folder in sorted(self._computers(place), key=lambda f: f.name != name):
            try:
                holds = self._reader.read(folder)
            except Unread as exc:
                unread = unread or (exc if folder.name == name else None)
                continue
            if holds and holds["writer"] == self._settings["writer"]:
                return folder
        if unread:
            raise unread            # it can be this computer's: no second one beside it
        holds = self._reader.read(base / name) if name else None
        if holds and not holds["writer"]:
            self._read_pits()
            if any(line["made_by"] == self._me for line in holds["pits"].values()):
                return base / name
        return None

    def _new_folder(self, place):
        """A folder for this computer, with its mark in it."""
        base = Path(place["path"]) / FOLDER
        base.mkdir(exist_ok=True)
        if not (base / "Read me.txt").exists():
            put(base / "Read me.txt", lambda fh: fh.write(READ_ME.encode("utf-8")))
        self._read_pits()
        name = backup_places.computer_name()
        for number in range(1, 1000):
            folder = base / (name if number == 1 else f"{name} {number}")
            with contextlib.suppress(FileExistsError):
                folder.mkdir()
            if folder.is_dir() and not any(folder.iterdir()):
                self._write_index(folder, {})
                fsync_directory(base)
                return folder
        raise PlaceError(f"There are too many folders called {name} in there already.")

    def _write_index(self, folder, lines):
        write_index(folder, self._settings["writer"], self._me, lines, __version__)
        self._reader.forget(folder)     # a stick's clock is too coarse to tell two writes apart

    def _save_settings(self):
        try:
            put_json(self.data / SETTINGS, self._settings)
        except OSError:                 # a full disk: it is written the next time
            _LOG.warning("could not write %s", self.data / SETTINGS, exc_info=True)

    @staticmethod
    def _why(exc, place):
        """What a person can do about an error at a place."""
        name, known = place["name"], disk_problem(exc, place["path"])
        if isinstance(exc, Unread) and place["kind"] == "cloud":
            return f"{name} could not be read. Go online, then choose it again."
        if known == DISK_FULL:
            return f"{name} is full. Make room on it, or choose another place."
        if sys.platform == "darwin" and getattr(exc, "errno", None) == errno.EPERM:
            return (f"This Mac does not let CryoPit use {name}. In System Settings, open Privacy & "
                    "Security, then Files and Folders, and turn it on for Terminal.")
        if known:
            return f"CryoPit may not write to {name}. Check that it is not locked, or choose another place."
        return f"{name} could not be used ({getattr(exc, 'strerror', None) or exc}). Try another place."

    # -- Copying --------------------------------------------------------------

    def _where(self, place, make=True):
        """(this computer's folder there, None), or (None, why there is none).
        Without make a folder that is missing is not made: (None, None)."""
        if place["kind"] != "drive":
            if not os.path.isdir(place["path"]):
                return None, "away"
            return self._my_folder(place) or (self._new_folder(place) if make else None), None
        for candidate in [place] + [backup_places.on_drive(place, d) for d in backup_places.drives()]:
            folder = self._my_folder(candidate)
            if folder:
                if candidate["path"] != place["path"]:      # another letter or name today
                    with self._lock:
                        place.update({k: candidate[k] for k in ("path", "name", "in")})
                return folder, None
        return None, "strange" if os.path.isdir(place["path"]) else "away"

    def _copy_changed(self):
        """Bring this computer's folder up to date with the pits here. When not
        auto, and nobody asked, only see how it stands."""
        place = self._settings["place"]
        pits, deleted, forgotten = self._read_pits()
        if not place:
            with self._lock:
                self._status["pits"] = len(pits)
            return
        with self._lock:
            asked, self._asked = self._asked, False
            copying = asked or self.auto
        folder = None
        try:
            folder, missing = self._where(place, make=copying)
            if missing:
                return self._stand(place, missing, pits)
            if not copying:
                return self._only_look(place, folder, pits)
            self._trouble = None
            self._bring_up_to_date(place, folder, pits, deleted, forgotten, asked)
            waiting = self._waiting(pits)
            if set(waiting) <= set(self._failed):
                self._stand(place, "problem" if waiting else "done", pits)
            elif asked or self.auto:            # changed while it was copied: once more
                self._due, self._asked = 0.0, asked
                self._stand(place, "copying", pits)
            else:                               # automatic was turned off meanwhile
                self._stand(place, "done", pits)
        except OSError as exc:
            offline = isinstance(exc, Unread) and place["kind"] == "cloud"
            if offline or self._gone(folder or place["path"]):      # or pulled out in the middle
                self._stand(place, "away", pits)
            else:
                _LOG.warning("backup folder: %s", exc)
                why = self._why(exc, place)
                if copying:
                    self._trouble = why
                self._stand(place, "problem", pits, why)

    def _only_look(self, place, folder, pits):
        """How many pits the next copy would take. Nothing is written there."""
        lines = ((folder and self._reader.read(folder)) or {"pits": {}})["pits"]
        self._to_copy(pits, lines)
        waiting = self._waiting(pits)
        trouble = self._trouble if waiting else None
        stuck = trouble or waiting and set(waiting) <= set(self._failed)
        self._stand(place, "problem" if stuck else "done", pits, trouble)

    @staticmethod
    def _gone(folder, wait=None):
        """After an error: whether the folder went away with its drive."""
        until = time.monotonic() + (GOING if wait is None else wait)
        while os.path.isdir(folder):
            if time.monotonic() >= until:
                return False
            time.sleep(0.1)
        return True

    def _stand(self, place, state, pits, message=None):
        """Say how things stand now, unless another place was chosen meanwhile."""
        with self._lock:
            if self._settings["place"] is not place:
                return
            waiting = self._waiting(pits)
            self._status = {
                "state": state, "message": message, "pits": len(pits), "waiting": len(waiting),
                "not_copied": [{"site_id": s, "site": pits[s]["site"] or pits[s]["pit_id"],
                                "date": pits[s]["date"], "message": self._failed[s][1]}
                               for s in waiting if s in self._failed]}
            self._save_settings()

    def _bring_up_to_date(self, place, folder, pits, deleted, forgotten, asked):
        holds = self._reader.read(folder)
        if holds is None:
            raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), str(folder))
        saved = self._settings["saved"]
        # A line read from a pit's file does not have the fingerprint: it is here.
        lines = {s: {**line, "fingerprint": line["fingerprint"] or saved.get(s, "")}
                 for s, line in holds["pits"].items()}
        strays = holds["strays"]
        newer = {s for s, line in lines.items()
                 if s in pits and line["revisions"][-1] not in pits[s]["revisions"]}
        again = {s for s, pit in pits.items() if pit["again"]}
        self._forget_no_more(again - newer)
        if newer - again:       # what was deleted for good is no newer version
            # Something in there is newer than what is here: an older backup was
            # restored on this computer, or a copy of this computer writes there
            # too. That folder stays as it is, and its pits are offered on Home.
            with self._lock:
                self._settings.update(writer=str(uuid.uuid4()), saved={})
            folder, lines, strays = self._new_folder(place), {}, []
        with self._lock:
            self._settings["folder"] = folder.name
        for old in [folder / s["file"] for s in strays if s["made_by"] == self._me] \
                + list(folder.glob(f"{TEMP}*.tmp")):        # what a pulled drive cut off
            old.unlink(missing_ok=True)

        gone = [lines.pop(s) for s in list(lines) if s in forgotten]
        moved = [line for s, line in lines.items() if line["deleted"] != (s in deleted)]
        for line in moved:
            line["deleted"] = not line["deleted"]
        if gone or moved or not holds["whole"]:
            self._write_index(folder, lines)
        for line in gone:
            (folder / line["file"]).unlink(missing_ok=True)

        todo = self._to_copy(pits, lines)
        behind, written = [], time.monotonic()      # copied, and not written down yet
        try:
            for done, site_id in enumerate(todo):
                with self._lock:
                    if self._settings["place"] is not place or not (asked or self.auto):
                        return
                    self._status.update(state="copying", message=None, done=done, of=len(todo))
                self._quietly(self._add_wished)     # someone may be waiting for theirs
                if self._copy(folder, site_id, pits[site_id], lines):
                    behind.append(site_id)
                if behind and time.monotonic() - written > 5:
                    self._note(place, folder, lines, behind)
                    behind, written = [], time.monotonic()
        finally:
            if behind:                              # also when the drive is full now
                self._note(place, folder, lines, behind)

    def _forget_no_more(self, site_ids):
        """These were deleted for good here, are here again, and the folder has no
        older copy of them any more: they are pits like any other."""
        if site_ids:
            with contextlib.closing(get_conn(str(self.db))) as conn:
                conn.executemany("DELETE FROM forgotten_pits WHERE site_id=?", [(s,) for s in site_ids])

    def _note(self, place, folder, lines, copied):
        """Write down what is copied, there and here."""
        self._write_index(folder, lines)
        with self._lock:
            if self._settings["place"] is place:
                self._settings["saved"].update({s: lines[s]["fingerprint"] for s in copied})
                self._settings["saved_at"] = _now()
                self._save_settings()

    def _to_copy(self, pits, lines):
        """The pits to copy now. A pit whose copy is gone, or no longer what is
        here, does not count as saved until it is copied again."""
        need = [s for s, pit in pits.items() if self._needs_copy(s, pit, lines.get(s))]
        with self._lock:
            self._settings["saved"] = {s: f for s, f in self._settings["saved"].items()
                                       if s in lines and s not in need}
        return [s for s in need if not self._just_failed(s, pits[s])]

    def _just_failed(self, site_id, pit):
        failed = self._failed.get(site_id)
        return bool(failed) and failed[0] == self._tried(pit) and time.monotonic() - failed[2] < AGAIN

    def _needs_copy(self, site_id, pit, line):
        return (line is None or not line["here"]
                or self._settings["saved"].get(site_id) != pit["fingerprint"]
                or line["revisions"][-1] != pit["revisions"][-1]        # an older index came back
                or not pit["photos"] <= set(line["photos"]))    # one was gone then, and is back

    def _tried(self, pit):
        """What a copy is tried of. Once anything was saved, or a photograph's file
        is back, a pit that was not copied is worth another try."""
        return self._saves, pit["fingerprint"], pit["photos"]

    def _copy(self, folder, site_id, pit, lines):
        """Copy one pit. False when it could not be copied, or changed just now."""
        tried = self._tried(pit)        # now: what is saved while it is copied counts
        old = lines.get(site_id)
        with scratch(self.data) as tmp:
            made = Path(tmp) / "pit.zip"
            try:
                transfer.create_transfer(made, site_id, db_path=self.db, export_dir=self.exports,
                                         owner=self.owner, gate=contextlib.nullcontext,
                                         replaces=set(old["photos"]) if old and old["here"] else set(),
                                         made_on=folder.name)
            except Exception as exc:        # of this pit alone: the others go on
                if isinstance(exc, transfer.TransferError):
                    why = str(exc)
                else:
                    _LOG.warning("backup folder: %s was not copied", pit["pit_id"], exc_info=True)
                    why = disk_problem(exc, self.data) or stop_reason(exc, self.data) or (
                        f"It could not be copied. {self._again()}")
                self._failed[site_id] = (tried, why, time.monotonic())
                return False
            self._failed.pop(site_id, None)
            line = line_from_zip(made)
            if not line or line["revisions"] != pit["revisions"]:
                return False
            line.update(file=file_name(line, lines), fingerprint=pit["fingerprint"], here=True)
            if shutil.disk_usage(folder).free < line["size"] + SPARE:
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
            target = folder / line["file"]
            with open(made, "rb") as src:
                put(target, lambda fh: shutil.copyfileobj(src, fh, 1024 * 1024))
            if sha256_file(target) != sha256_file(made):
                raise OSError(errno.EIO, "it does not read back what was written")
        lines[site_id] = line
        if old and old["file"] != line["file"]:
            self._write_index(folder, lines)
            (folder / old["file"]).unlink(missing_ok=True)
        return True

    # -- What others have -----------------------------------------------------

    def _look_around(self):
        """Every computer's folder at the chosen place and on the drives that
        are connected, and what it has that is not here."""
        pits, deleted, forgotten = self._read_pits()
        chosen = self._settings["place"]
        places = {d["path"]: d for d in backup_places.drives()}
        if chosen:
            places.setdefault(chosen["path"], chosen)
        found = {}
        for place in places.values():
            for folder in self._computers(place):
                with contextlib.suppress(Unread):
                    holds = self._reader.read(folder)
                    if holds:
                        found[folder] = (place["name"], holds)
        self._reader.keep_only(found)

        best, blocked, both = {}, {folder: [] for folder in found}, {}
        with contextlib.closing(get_conn(str(self.db))) as conn:
            for folder, (_, holds) in found.items():
                mine = holds["writer"] == self._settings["writer"]
                for site_id, line in holds["pits"].items():
                    if line["deleted"] or site_id in deleted or site_id in forgotten:
                        continue
                    word, why = self._compare(conn, line, pits.get(site_id))
                    if word in ("conflict", "both"):
                        # Someone can choose between two versions, once the copy is there.
                        choice = word == "both" and line["here"]
                        blocked[folder].append({"site": line["site"] or line["pit_id"], "date": line["date"],
                                                "message": why, **({"site_id": site_id} if choice else {})})
                        if choice:
                            both[_source(folder), site_id] = folder / line["file"]
                    elif word != "already":
                        # One pit can be in several folders. The latest version
                        # counts, then this computer's own backup, then the
                        # computer it was recorded on.
                        rank = (line["here"], len(line["revisions"]), len(line["photos"]),
                                mine, line["origin"] == holds["installation"])
                        if site_id not in best or rank > best[site_id][0]:
                            best[site_id] = (rank, folder, word, line)
        sources, offers = [], {}
        for folder, (place_name, holds) in found.items():
            mine = holds["writer"] == self._settings["writer"]
            offered = [(word, line) for _, where, word, line in best.values() if where == folder]
            ready = [line for _, line in offered if line["here"]]
            if mine and not offered:
                continue
            source = _source(folder)
            offers[source] = (folder, sorted(ready, key=lambda line: line["date"]), place_name, mine)
            sources.append({
                "id": source, "name": folder.name, "mine": mine, "place": place_name,
                "pits": sum(not line["deleted"] for line in holds["pits"].values()),
                "new": sum(word == "new" and line["here"] for word, line in offered),
                "changed": sum(word != "new" and line["here"] for word, line in offered),
                "arriving": len(offered) - len(ready), "blocked": blocked[folder],
                "hidden": all(self._settings["hidden"].get(line["site_id"]) == line["revisions"][-1]
                              for line in ready)})
        with self._lock:
            self._sources = sorted(sources, key=lambda s: (not s["mine"], s["name"].lower()))
            self._offers, self._both = offers, both

    def _compare(self, conn, line, here):
        """transfer.compare(), without a question for what is plainly here."""
        if here and line["revisions"][-1] in here["revisions"] and set(line["photos"]) <= here["photos"]:
            return "already", ""
        if line["payload"] > PAYLOAD_VERSION:
            return "conflict", transfer.NEWER
        return transfer.compare(conn, as_record(line), self.owner, self.exports)

    def _add_wished(self):
        """Add the pits someone pressed Add for, one at a time."""
        while self._wishes:
            source = self._wishes[0]
            folder, lines, place, mine = self._offers.get(source, NOTHING)
            before, left_out, count = set(self._read_pits()[0]), [], {"added": 0, "updated": 0}
            gone, wait = "", GOING
            for done, line in enumerate(lines):
                with self._lock:
                    self._adding = {"source": source, "done": done, "of": len(lines)}
                why = self._add_one(folder, line)
                if why == UNREAD:
                    if self._gone(folder, wait):
                        gone = place        # the rest is offered again when it is back
                        break
                    wait = 0
                if why:
                    left_out.append({"site": line["site"] or line["pit_id"], "date": line["date"],
                                     "message": why})
                else:
                    count["updated" if line["site_id"] in before else "added"] += 1
            with self._lock:
                self._wishes.remove(source)
                self._adding = None
                self._added = {"id": uuid.uuid4().hex, "source": source,
                               "name": folder.name if folder else "", "mine": mine, "of": len(lines),
                               **count, "gone": gone, "left_out": left_out}
                self._saves += 1
                self._due = 0.0         # they are pits of this computer now: copy them too

    def _add_one(self, folder, line):
        """Add one pit. Returns why it was left out, or None."""
        try:
            with scratch(self.data) as tmp:
                if shutil.disk_usage(self.data).free < 3 * line["size"] + SPARE:
                    return DISK_FULL
                here = Path(tmp) / "pit.zip"        # first, so a slow drive keeps nobody waiting
                try:
                    shutil.copyfile(folder / line["file"], here)
                except OSError as exc:
                    return DISK_FULL if disk_problem(exc, self.data) == DISK_FULL else UNREAD
                report = transfer.import_transfer(here, destination_owner=self.owner,
                                                  db_path=self.db, export_dir=self.exports)
        except (transfer.TransferError, MaintenanceBusy) as exc:
            return str(exc)
        except Exception as exc:            # of this pit alone: the others go on
            why = stop_reason(exc, self.data)
            _LOG.warning("backup folder: %s was not added: %s", line["pit_id"], why or exc,
                         exc_info=not why)
            return why or "CryoPit could not add it."
        [item] = report["items"]
        return None if item["result"] in ("imported", "already") else item["message"]


# The one this server keeps, once start() ran. None on a server for several
# people, where whoever runs it makes the backups (ops.py).
keeper = None


def start():
    global keeper
    keeper = BackupFolder()
    keeper.start()
