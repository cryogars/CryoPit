"""Where the backup folder can go: the drives that are connected, the folders a
cloud service keeps in step, or any other folder of this computer.

Nothing here opens a file on a drive or in a cloud folder. A Mac asks the
person before a program may do that, and should ask only once they chose one.
"""
from __future__ import annotations

import contextlib
import os
import re
import socket
import stat
import string
import subprocess
import sys
import unicodedata
from pathlib import Path

_CLOUDS = {"OneDrive": "OneDrive", "Dropbox": "Dropbox", "GoogleDrive": "Google Drive",
           "Box": "Box", "iCloudDrive": "iCloud Drive", "Nextcloud": "Nextcloud"}
_MIRRORED = re.compile(r"My Drive( \(.+\))?")     # what Google Drive calls its folder when it mirrors


def _entries(folder):
    """The folders in a folder, by name; none when it cannot be read."""
    try:
        with os.scandir(folder) as it:
            found = [e for e in it if not e.name.startswith(".")]
    except OSError:
        return []
    return sorted((e for e in found if _is_dir(e)), key=lambda e: e.name.lower())


def _is_dir(entry):
    try:
        return entry.is_dir()
    except OSError:
        return False


def _place(path, name, kind, writable=True, inside=""):
    return {"path": str(path), "name": name, "kind": kind, "writable": writable, "in": inside}


def _google(root, name):
    """Google Drive's own folder takes no files. My Drive in it does, and so do
    the shared drives beside it."""
    mine = os.path.join(root, "My Drive")
    return {**_place(mine, name, "cloud", os.path.isdir(mine)), "root": str(root)}


def _root(place):
    return place.get("root") or place["path"]


def drives():
    """USB sticks, disks and network folders, each at its root. Not the disk
    this computer starts from."""
    if sys.platform == "win32":
        return [d for d in _windows_drives() if d["kind"] == "drive"]
    if sys.platform == "darwin":
        # The startup disk is in /Volumes too, as a link.
        roots = [e for e in _entries("/Volumes")
                 if not e.is_symlink() and not e.name.startswith("com.apple.")]
    else:
        user = Path.home().name
        roots = [e for base in (f"/media/{user}", f"/run/media/{user}", "/media", "/mnt")
                 for e in _entries(base)]
    found = []
    for entry in roots:
        with contextlib.suppress(OSError):
            if os.path.ismount(entry.path):
                locked = os.statvfs(entry.path).f_flag & os.ST_RDONLY
                found.append(_place(entry.path, entry.name, "drive",
                                    not locked and _may_write(entry.path)))
    return found


def _may_write(folder):
    """Whether this person may write there, going by its owner and rights. It is
    not tried out: this runs for every drive, a camera's card too."""
    look = os.stat(folder)
    return bool(look.st_mode & 0o002 or look.st_mode & 0o200 and look.st_uid == os.getuid()
                or look.st_mode & 0o020 and look.st_gid in os.getgroups())


def _windows_drives():
    import ctypes
    kernel = ctypes.windll.kernel32
    kernel.SetErrorMode(1)   # a card reader without a card is no reason for a dialog
    system = os.environ.get("SystemDrive", "C:").upper()
    letters = kernel.GetLogicalDrives()
    found = []
    for bit, letter in enumerate(string.ascii_uppercase):
        root = f"{letter}:\\"
        # 2 is a stick or a card, 3 a disk, 4 a network folder.
        kind = kernel.GetDriveTypeW(root) if letters >> bit & 1 and f"{letter}:" != system else 0
        if kind not in (2, 3, 4):
            continue
        if kind == 4:            # asking an unreachable server takes half a minute
            found.append(_place(root, f"{letter}:", "drive"))
            continue
        label, flags = ctypes.create_unicode_buffer(261), ctypes.c_ulong()
        if not kernel.GetVolumeInformationW(root, label, 261, None, None, ctypes.byref(flags), None, 0):
            continue             # nothing in it
        if os.path.isdir(root + "My Drive") or label.value.startswith("Google Drive"):
            found.append(_google(root, f"Google Drive ({letter}:)"))
        else:
            found.append(_place(root, f"{label.value or 'Drive'} ({letter}:)", "drive",
                                not flags.value & 0x80000))   # read-only
    return found


def _cloud_name(folder):
    """'OneDrive-BoiseState' or 'OneDrive - Boise State', as a person says it."""
    service, _, account = (part.strip() for part in folder.partition("-"))
    name = _CLOUDS.get(service.replace(" ", ""), service)
    return name if account in ("", service, "Personal") else f"{name} ({account})"


def clouds():
    """The folders on this computer that a cloud service keeps in step."""
    home, found = Path.home(), []
    if sys.platform == "darwin":
        icloud = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
        if icloud.is_dir():
            found.append(_place(icloud, "iCloud Drive", "cloud"))
        for entry in _entries(home / "Library" / "CloudStorage"):
            name = _cloud_name(entry.name)
            if entry.name.startswith("GoogleDrive"):
                found.append(_google(entry.path, name))
            elif not entry.name.startswith("iCloudDrive"):  # set aside when iCloud was turned off
                found.append(_place(entry.path, name, "cloud"))
    if sys.platform == "win32":
        found += [d for d in _windows_drives() if d["kind"] == "cloud"]
    streams = any("root" in p and p["writable"] for p in found)
    known = "|".join(_CLOUDS)
    for entry in _entries(home):
        if re.match(rf"({known}|Google Drive)( ?-|$)", entry.name):
            found.append(_place(entry.path, _cloud_name(entry.name), "cloud"))
        elif _MIRRORED.fullmatch(entry.name) and not streams:   # else it can be from before
            found.append(_place(entry.path, entry.name.replace("My", "Google", 1), "cloud"))
    seen, unique = set(), []
    for place in found:
        real = os.path.realpath(place["path"])     # ~/Dropbox can be a link to the other
        if real not in seen:
            seen.add(real)
            unique.append(place)
    return unique


def _inside(path, root):
    try:
        Path(path).relative_to(root)
        return True
    except ValueError:
        return False


def describe(path):
    """A folder someone chose, as a place: which kind it is, and its name. One
    inside a drive or a cloud folder also says where in there ("sub")."""
    path = Path(path)
    for place in clouds() + drives():
        root, real = os.path.realpath(_root(place)), os.path.realpath(path)
        if real in (root, os.path.realpath(place["path"])):
            return place
        if _inside(real, root):
            return {**place, "path": str(path), "name": path.name, "in": place["name"],
                    "sub": os.path.relpath(real, root)}
    return _place(path, path.name or str(path), "folder")


def on_drive(place, drive):
    """A place that is a folder on a drive, on this drive: Windows can give a
    drive another letter each time."""
    if not place.get("sub"):
        return drive
    return {**place, "path": os.path.join(drive["path"], place["sub"]), "in": drive["name"]}


def folders(path=None):
    """The folders in a folder, to pick one from. Without a path, where to begin."""
    if not path:
        return {"path": "", "name": "", "up": None,
                "folders": [{"path": str(Path.home()), "name": Path.home().name}]
                + [{"path": _root(p), "name": p["name"]} for p in clouds() + drives()
                   if p["writable"] or "root" in p]}
    here = Path(path)
    if not here.is_absolute():
        raise ValueError("not a whole path")
    os.listdir(here)     # says why, when it may not be read
    top = {_root(p): p["name"] for p in clouds() + drives()}
    return {"path": str(here), "name": top.get(str(here)) or here.name or str(here),
            "up": "" if str(here) in (*top, str(Path.home()), here.anchor) else str(here.parent),
            "folders": [{"path": e.path, "name": e.name} for e in _entries(here) if not _hidden(e)]}


def _hidden(entry):
    try:
        return bool(getattr(entry.stat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_HIDDEN)
    except OSError:
        return True


def computer_name():
    """What this computer is called, as the name of a folder on any system."""
    name = ""
    if sys.platform == "darwin":
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            name = subprocess.run(["scutil", "--get", "ComputerName"], capture_output=True,
                                  text=True, timeout=5).stdout
    return folder_name(name.strip() or os.environ.get("COMPUTERNAME")
                       or socket.gethostname().split(".")[0])


def folder_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]+', " ", unicodedata.normalize("NFC", name or ""))
    name = " ".join(name.split())[:40].strip(" .") or "Computer"
    if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", name):
        name += " computer"      # Windows keeps these names for itself
    return name
