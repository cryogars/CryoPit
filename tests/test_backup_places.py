"""Where the backup folder can go (cryopit/backup_places.py), on each system.

Run:  python3 tests/test_backup_places.py
"""
from __future__ import annotations

import ctypes
import os
import sys
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cryopit import backup_places as places  # noqa: E402


def _home(*folders):
    home = Path(tempfile.mkdtemp(prefix="cryopit-places-"))
    for folder in folders:
        (home / folder).mkdir(parents=True)
    return home


def _clouds(home, system):
    """The cloud folders this home has on offer."""
    with patch.object(places.sys, "platform", system), patch.object(places.Path, "home", lambda: home), \
            patch.object(places, "_windows_drives", list):
        return {p["name"]: Path(p["path"]).relative_to(home).as_posix()
                for p in places.clouds() if p["writable"]}


def test_cloud_folders_on_a_mac():
    found = _clouds(_home("Library/Mobile Documents/com~apple~CloudDocs",
                          "Library/CloudStorage/OneDrive-BoiseState",
                          "Library/CloudStorage/OneDrive-Personal",
                          "Library/CloudStorage/GoogleDrive-me@example.edu/My Drive",
                          "Library/CloudStorage/GoogleDrive-old@example.edu",     # signed out
                          "Library/CloudStorage/iCloudDrive-iCloudDrive (24.12.2026, 9.10)",
                          "Library/CloudStorage/Box-Box", "Documents"), "darwin")
    assert found == {
        "iCloud Drive": "Library/Mobile Documents/com~apple~CloudDocs",
        "OneDrive (BoiseState)": "Library/CloudStorage/OneDrive-BoiseState",
        "OneDrive": "Library/CloudStorage/OneDrive-Personal",
        "Google Drive (me@example.edu)": "Library/CloudStorage/GoogleDrive-me@example.edu/My Drive",
        "Box": "Library/CloudStorage/Box-Box"}, found


def test_cloud_folders_on_windows_and_linux():
    found = _clouds(_home("OneDrive", "OneDrive - Boise State University", "Dropbox", "Box", "iCloudDrive",
                          "Google Drive", "Boxes", "OneDriveTemp", "Documents"), "win32")
    assert found == {"OneDrive": "OneDrive", "Dropbox": "Dropbox", "Box": "Box", "iCloud Drive": "iCloudDrive",
                     "OneDrive (Boise State University)": "OneDrive - Boise State University",
                     "Google Drive": "Google Drive"}, found
    assert _clouds(_home("Dropbox", "Nextcloud", "Music"), "linux") == {"Dropbox": "Dropbox", "Nextcloud": "Nextcloud"}


def test_google_drive_and_its_shared_drives():
    """Its own folder takes no files. My Drive does, and so do the shared drives
    beside it and what others share, which it keeps in a hidden folder."""
    google = "Library/CloudStorage/GoogleDrive-me@example.edu"
    home = _home(f"{google}/My Drive", f"{google}/Shared drives/CryoGARS/Pits",
                 f"{google}/.shortcut-targets-by-id/1a2b/SnowEx 2027", "Documents")
    (home / google / "My Drive/SnowEx 2027").symlink_to(home / google / ".shortcut-targets-by-id/1a2b/SnowEx 2027")
    name = "Google Drive (me@example.edu)"
    with patch.object(places.Path, "home", lambda: home), patch.object(places.sys, "platform", "darwin"), \
            patch.object(places, "drives", list):
        said = {folder: places.describe(home / google / folder) for folder in (
            "", "My Drive", "Shared drives/CryoGARS/Pits", "My Drive/SnowEx 2027")}
        start, inside = places.folders(), places.folders(str(home / google))
        deeper = places.folders(str(home / google / "Shared drives"))
    assert [(p["name"], p["kind"], p["in"]) for p in said.values()] == [
        (name, "cloud", ""), (name, "cloud", ""), ("Pits", "cloud", name), ("SnowEx 2027", "cloud", name)], said
    assert Path(said[""]["path"]) == home / google / "My Drive", "its own folder stands for My Drive"
    assert [f["name"] for f in start["folders"]] == [home.name, name]
    assert inside["name"] == name and inside["up"] == "", inside
    assert [f["name"] for f in inside["folders"]] == ["My Drive", "Shared drives"]
    assert Path(deeper["up"]) == home / google and [f["name"] for f in deeper["folders"]] == ["CryoGARS"]


def test_google_drive_when_it_mirrors():
    assert _clouds(_home("My Drive", "My Drive (lab@example.edu)", "My Drives"), "win32") == {
        "Google Drive": "My Drive", "Google Drive (lab@example.edu)": "My Drive (lab@example.edu)"}
    google = "Library/CloudStorage/GoogleDrive-me@example.edu"
    home = _home("My Drive", f"{google}/Shared drives")
    assert _clouds(home, "darwin") == {"Google Drive": "My Drive"}
    with patch.object(places.Path, "home", lambda: home), patch.object(places.sys, "platform", "darwin"), \
            patch.object(places, "drives", list):
        assert [f["name"] for f in places.folders()["folders"]] == [
            home.name, "Google Drive (me@example.edu)", "Google Drive"], "its shared drives never mirror"
    assert _clouds(_home("My Drive", f"{google}/My Drive"), "darwin") == {
        "Google Drive (me@example.edu)": f"{google}/My Drive"}, "the other can be from before it stopped"


def test_one_cloud_folder_reached_two_ways_is_listed_once():
    home = _home("Library/CloudStorage/Dropbox")
    (home / "Dropbox").symlink_to(home / "Library/CloudStorage/Dropbox")
    assert _clouds(home, "darwin") == {"Dropbox": "Library/CloudStorage/Dropbox"}


class Kernel32:
    """Windows' own functions, for a computer with these drives:
    letter -> (kind, label, read-only), a label of None for an empty card reader."""
    def __init__(self, drives):
        self.drives, self.asked = drives, []

    def SetErrorMode(self, mode):
        self.mode = mode

    def GetLogicalDrives(self):
        return sum(1 << (ord(letter) - 65) for letter in self.drives)

    def GetDriveTypeW(self, root):
        return self.drives[root[0]][0]

    def GetVolumeInformationW(self, root, label, size, _serial, _longest, flags, _name, _name_size):
        self.asked.append(root[0])
        _, name, locked = self.drives[root[0]]
        if name is None:
            return 0
        label.value, flags._obj.value = name, 0x80000 if locked else 0
        return 1


def test_drives_on_windows():
    kernel = Kernel32({"C": (3, "Windows", False), "D": (3, "Data", False), "E": (2, "KINGSTON", False),
                       "F": (2, None, False), "G": (3, "Google Drive", False), "H": (2, "", False),
                       "I": (2, "OLD CARD", True), "M": (3, "Google Drive", False),
                       "R": (5, "DVD", True), "Z": (4, None, False)})
    with patch.object(ctypes, "windll", types.SimpleNamespace(kernel32=kernel), create=True), \
            patch.object(places.sys, "platform", "win32"), patch.dict(os.environ, {"SystemDrive": "C:"}), \
            patch.object(places.os.path, "isdir", lambda p: p.replace("/", "") == "G:\\My Drive"), \
            patch.object(places.Path, "home", lambda: _home()):
        drives, clouds = places.drives(), places.clouds()
    assert [(d["name"], d["path"], d["writable"]) for d in drives] == [
        ("Data (D:)", "D:\\", True), ("KINGSTON (E:)", "E:\\", True), ("Drive (H:)", "H:\\", True),
        ("OLD CARD (I:)", "I:\\", False), ("Z:", "Z:\\", True)], drives
    assert [(c["name"], c["root"], c["writable"]) for c in clouds] == [
        ("Google Drive (G:)", "G:\\", True), ("Google Drive (M:)", "M:\\", False)], clouds    # M: mirrors
    assert "Z" not in kernel.asked, "a server that is away would take half a minute to say so"
    assert kernel.mode == 1, "no dialog about an empty card reader"


def test_drives_on_a_mac_and_on_linux():
    """A stick, a read-only disk image, a disk that belongs to the system, an
    empty folder where something was mounted, and the startup disk's link."""
    if sys.platform == "win32":
        return      # owners and rights are something else there
    for system, base in (("darwin", "Volumes"), ("linux", "media/maria")):
        root = _home("STICK", "Installer", "Time Machine", "Old", "com.apple.TimeMachine.localsnapshots")
        (root / "Macintosh HD").symlink_to("/")
        (root / "Time Machine").chmod(0o555)
        entries, listed = places._entries, []
        lists = lambda folder: listed.append(folder) or (  # noqa: E731
            entries(root) if folder.strip("/") == base else [])
        with patch.object(places.sys, "platform", system), patch.object(places, "_entries", lists), \
                patch.object(places.Path, "home", lambda: Path("/home/maria")), \
                patch.object(places.os, "access", lambda *a: sys.exit("a drive is not tried out")), \
                patch.object(places.os.path, "ismount", lambda p: Path(p).name in ("STICK", "Installer", "Time Machine")), \
                patch.object(places.os, "ST_RDONLY", 1, create=True), \
                patch.object(places.os, "statvfs", lambda p: types.SimpleNamespace(
                    f_flag=int(Path(p).name == "Installer")), create=True):
            found = {d["name"]: d["writable"] for d in places.drives()}
        assert found == {"STICK": True, "Installer": False, "Time Machine": False}, (system, found)
        assert all(folder.startswith(("/Volumes", "/media", "/run/media", "/mnt")) for folder in listed), listed


def test_the_drives_of_this_computer_can_be_listed():
    for drive in places.drives():       # whatever is plugged in here
        assert Path(drive["path"]).is_absolute() and drive["name"] and drive["kind"] == "drive", drive


def test_a_folder_says_which_place_it_is_in():
    home = _home("Dropbox/SnowEx/2027", "Documents/Field notes")
    with patch.object(places.Path, "home", lambda: home), patch.object(places.sys, "platform", "linux"), \
            patch.object(places, "drives", list):
        said = [(p["name"], p["kind"], p["in"]) for p in map(places.describe, (
            home / "Dropbox", home / "Dropbox/SnowEx/2027", home / "Documents/Field notes"))]
        deep = places.describe(home / "Dropbox/SnowEx/2027")
    assert said == [("Dropbox", "cloud", ""), ("2027", "cloud", "Dropbox"), ("Field notes", "folder", "")], said
    assert Path(deep["sub"]) == Path("SnowEx/2027")
    drive = places._place(home / "F", "STICK (F:)", "drive")
    there = places.on_drive(deep, drive)
    assert (Path(there["path"]), there["name"], there["in"]) == (home / "F/SnowEx/2027", "2027", "STICK (F:)"), there
    assert places.on_drive(places._place(home / "E", "STICK (E:)", "drive"), drive) == drive


def test_a_computers_name_can_be_a_folder_on_every_system():
    for name, folder in (("Maria’s MacBook Pro", "Maria’s MacBook Pro"), ("lab/field: 2", "lab field 2"),
                         ("  spaced   out. ", "spaced out"), ("con", "con computer"), ("LPT1", "LPT1 computer"),
                         ("...", "Computer"), ("", "Computer"), (None, "Computer"), ("Schnee-Rechner", "Schnee-Rechner"),
                         ("e\u0301te\u0301", "\u00e9t\u00e9"), ("x" * 90, "x" * 40)):
        assert places.folder_name(name) == folder, (name, places.folder_name(name))
    assert places.computer_name(), "this one has a name"


if __name__ == "__main__":
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for test in tests:
        test()
        print("PASS", test.__name__)
    print(f"{len(tests)} backup place tests passed")
