"""The backup folder (cryopit/backup_folder.py), with several computers and
drives made of plain folders.

Each computer is a CryoPit of its own: its data folder, its database, its
backup folder thread, run by hand here (round()). The drives are folders too,
plugged in and pulled out by listing them or not.

Run:  python3 tests/test_backup_folder.py
"""
from __future__ import annotations

import contextlib
import errno
import hashlib
import importlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import types
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="cryopit-backup-folder-"))

if "flask" not in sys.modules:
    flask_stub = types.ModuleType("flask")
    flask_stub.request = types.SimpleNamespace(headers={})
    flask_stub.has_request_context = lambda: False
    sys.modules["flask"] = flask_stub

DRIVES, CLOUDS = [], []         # what every computer sees now


STILL_THERE = ("Skyway20260210 is missing a photo that the backup still has. "
               "Restore it below, or delete it in Attachments.")


def place(path, kind="drive", writable=True):
    Path(path).mkdir(parents=True, exist_ok=True)
    return {"path": str(path), "name": Path(path).name, "kind": kind, "writable": writable, "in": ""}


class Computer:
    """A laptop with CryoPit. Its modules are its own, as in a program of its own."""
    count = 0

    def __init__(self, name, data=None):
        Computer.count += 1
        self.name = name
        self.data = Path(data or TMP / f"data-{Computer.count}")
        os.environ["CRYOPIT_DATA_DIR"] = str(self.data)
        package = f"_cryopit_{Computer.count}"
        module = types.ModuleType(package)
        module.__path__ = [str(ROOT / "cryopit")]
        module.__version__ = "test"
        sys.modules[package] = module
        for part in ("db", "archive_lifecycle", "attachment_storage", "trash", "transfer",
                     "backup_places", "backup_files", "backup_folder", "send", "receive"):
            setattr(self, part, importlib.import_module(f"{package}.{part}"))
        self.backup_places.drives = lambda: [dict(d) for d in DRIVES]
        self.backup_places.clouds = lambda: [dict(c) for c in CLOUDS]
        self.backup_places.computer_name = lambda: name
        self.backup_folder.GOING = 0
        self.db.init_db()
        self.start()

    def start(self):
        """Close CryoPit and open it again."""
        self.keeper = self.backup_folder.BackupFolder()

    def round(self, n=1):
        for _ in range(n):
            self.keeper.round()
        return self.keeper.status()

    def archive(self, site, date="2026-02-10", density=250, site_id=None, pid=None):
        payload = {
            "meta": {"pit_id": pid or f"{site.replace(' ', '')}{date.replace('-', '')}",
                     "campaign": "WY2026", "date": date, "location": "Grand Mesa", "site": site,
                     "total_depth": 100, "recorded_by": "A", "surveyors": "B",
                     "density_resolution_method": "interval_precedence"},
            "weather": {}, "ground": {}, "temperature": [],
            "density": [{"top": 100, "bottom": 0, "a": density, "b": density + 5, "c": None}],
            "lwc": [], "stratigraphy": [], "ssa": [], "ssa_calibration": {}, "instruments": [],
            "attachment_manifest": []}
        result = self.archive_lifecycle.archive_payload(
            payload, site_id, lambda _: (b"\x89PNG\r\n\x1a\nPNG", b"%PDF-1.4\nPDF"))
        assert result["ok"], result
        self.keeper.changed()
        return result["site_id"]

    def sql(self, text, *values):
        conn = sqlite3.connect(self.data / "cryopit.db")
        try:
            rows = conn.execute(text, values).fetchall()
            conn.commit()
            return rows
        finally:
            conn.close()

    def folder_of(self, site_id):
        [[folder]] = self.sql("SELECT export_folder FROM sites WHERE site_id=?", site_id)
        return self.data / "exports" / folder

    def photo(self, site_id, data=b"\xff\xd8\xffphoto", name="wall.jpg"):
        rel = self.attachment_storage.target_relpath("pitwall", None, None, name)
        path, digest = self.folder_of(site_id) / rel, hashlib.sha256(data).hexdigest()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.sql("INSERT INTO attachments(site_id,category,filename,sha256,storage_status,pending_delete)"
                 " VALUES (?,'pitwall',?,?,'stored',0)", site_id, name, digest)
        self.sql("INSERT INTO attachment_uploads(queue_id,site_id,category,original_filename,status,"
                 "attachment_id,server_sha256) SELECT ?,site_id,category,filename,'stored',attachment_id,"
                 "sha256 FROM attachments WHERE site_id=? AND sha256=?", str(uuid.uuid4()), site_id, digest)
        self.keeper.changed()
        return path

    def delete_photo(self, site_id, data=b"\xff\xd8\xffphoto"):
        """The x on the photograph in the pit's Attachments."""
        [[number]] = self.sql("SELECT attachment_id FROM attachments WHERE site_id=? AND sha256=?",
                              site_id, hashlib.sha256(data).hexdigest())
        assert self.attachment_storage.begin_delete(site_id, number, "local")["ok"]
        self.keeper.changed()

    def photos(self, site_id):
        """What its folder has, and what the database says about each."""
        said = dict(self.sql("SELECT filename,storage_status FROM attachments WHERE site_id=?", site_id))
        files = {p.name for p in (self.folder_of(site_id) / "uploads").rglob("*.jpg")}
        assert files == {n for n, status in said.items() if status == "stored"}, (files, said)
        return said

    def pits(self):
        return sorted(r[0] for r in self.sql("SELECT site FROM sites"))

    def shelf(self, root):
        """Its own folder at a place."""
        return Path(root) / "CryoPit backup" / self.keeper._settings["folder"]

    def index(self, root):
        return json.loads((self.shelf(root) / "pits.json").read_text("utf-8"))


def pull(drive):
    """The drive is pulled out."""
    os.rename(drive["path"], drive["path"] + "-out")
    DRIVES.clear()


def plug(drive):
    os.rename(drive["path"] + "-out", drive["path"])
    DRIVES.append(drive)


def setup(*names):
    DRIVES.clear()
    CLOUDS.clear()
    return [Computer(name) for name in names]


def stick(name):
    drive = place(TMP / f"stick-{uuid.uuid4().hex[:6]}" / name)
    DRIVES.append(drive)
    return drive


def zips(folder):
    return sorted(p.name for p in Path(folder).glob("*.zip"))


def offers(status):
    return {s["name"]: s["new"] + s["changed"] for s in status["sources"]}


def add_all(computer, name):
    [source] = [s for s in computer.keeper.status()["sources"] if s["name"] == name]
    computer.keeper.add(source["id"])
    return computer.round()["added"]


def test_choosing_a_drive_copies_every_pit_and_then_only_what_changed():
    [mac] = setup("Maria's MacBook")
    first, second = mac.archive("Skyway"), mac.archive("County Line")
    assert mac.keeper.status()["state"] == "off"
    drive = stick("KINGSTON")
    mac.keeper.choose(drive["path"])
    status = mac.round()
    assert (status["state"], status["pits"], status["waiting"]) == ("done", 2, 0), status
    assert status["saved_at"] and status["place"]["name"] == "KINGSTON"
    shelf = mac.shelf(drive["path"])
    assert shelf.name == "Maria's MacBook"
    assert zips(shelf) == ["WY2026_CountyLine20260210_20260210.zip", "WY2026_Skyway20260210_20260210.zip"]
    read_me = (shelf.parent / "Read me.txt").read_text("utf-8")
    assert "press Add" in read_me and "Add from file" in read_me
    for name in zips(shelf):
        mac.transfer.verify_transfer(shelf / name)
    before = {name: (shelf / name).stat().st_mtime_ns for name in zips(shelf)}
    index = (shelf / "pits.json").stat().st_mtime_ns
    mac.round(3)
    assert index == (shelf / "pits.json").stat().st_mtime_ns, "a round without a change writes nothing"
    mac.archive("Skyway", density=300, site_id=first)
    assert mac.keeper.status()["state"] == "copying", "said at once, before the thread gets to it"
    assert mac.round()["state"] == "done"
    after = {name: (shelf / name).stat().st_mtime_ns for name in zips(shelf)}
    assert [n for n in after if after[n] != before[n]] == ["WY2026_Skyway20260210_20260210.zip"]
    mac.photo(second)
    assert mac.round()["waiting"] == 0
    [line] = [n for n in mac.index(drive["path"])["pits"] if n["site_id"] == second]
    assert len(line["photos"]) == 1
    assert not list(shelf.glob("~*")), "nothing half written stays behind"


def test_a_new_laptop_gets_everything_back():
    old, new = setup("Old laptop", "New laptop")
    a, b = old.archive("Skyway"), old.archive("County Line", date="2026-02-11")
    old.archive("Skyway", density=310, site_id=a)
    old.photo(b)
    drive = stick("KINGSTON")
    old.keeper.choose(drive["path"])
    old.round()
    # Nothing to set up on the new one: the drive is enough.
    status = new.round()
    assert status["state"] == "off" and offers(status) == {"Old laptop": 2}, status
    added = add_all(new, "Old laptop")
    assert (added["added"], added["left_out"], added["name"]) == (2, [], "Old laptop")
    assert new.pits() == ["County Line", "Skyway"]
    tables = ("sites", "site_revisions", "attachments", "layers")
    for table in tables:
        n = "SELECT COUNT(*) FROM " + table
        assert old.sql(n) == new.sql(n), table
    assert old.sql("SELECT revision_id,raw_json FROM site_revisions ORDER BY 1") == \
        new.sql("SELECT revision_id,raw_json FROM site_revisions ORDER BY 1")
    for site_id in (a, b):
        files = lambda c: {p.relative_to(c.folder_of(site_id)).as_posix(): p.read_bytes()  # noqa: E731
                           for p in c.folder_of(site_id).rglob("*") if p.is_file()}
        assert files(old) == files(new)
    assert offers(new.round()) == {"Old laptop": 0}


def test_several_laptops_join_through_one_folder():
    a, b, c, lab = setup("Laptop A", "Laptop B", "Laptop C", "Lab")
    shared = place(TMP / f"cloud-{uuid.uuid4().hex[:6]}" / "OneDrive", "cloud")
    CLOUDS.append(shared)
    for laptop, sites in ((a, "One"), (b, "Two"), (c, "Three")):
        laptop.archive(sites + " x")
        laptop.archive(sites + " y", date="2026-02-12")
        laptop.keeper.choose(shared["path"])
        laptop.round()
    lab.keeper.choose(shared["path"])
    assert offers(lab.round()) == {"Laptop A": 2, "Laptop B": 2, "Laptop C": 2}
    for name in ("Laptop A", "Laptop B", "Laptop C"):
        assert add_all(lab, name)["left_out"] == []
    assert len(lab.pits()) == 6
    lab.round()
    assert len(zips(lab.shelf(shared["path"]))) == 6
    # Laptop A sees the others' pits in two folders each, and is offered them
    # once: from the laptop they were recorded on.
    assert offers(a.round()) == {"Lab": 0, "Laptop B": 2, "Laptop C": 2}
    # A change on a laptop reaches the lab as a newer version of the same pit.
    [[site_id]] = a.sql("SELECT site_id FROM sites WHERE site='One x'")
    a.archive("One x", density=333, site_id=site_id)
    a.round()
    status = lab.round()
    [source] = [s for s in status["sources"] if s["name"] == "Laptop A"]
    assert (source["new"], source["changed"]) == (0, 1)
    add_all(lab, "Laptop A")
    assert lab.sql("SELECT COUNT(*) FROM site_revisions WHERE site_id=?", site_id) == [(2,)]
    assert len(lab.pits()) == 6


def test_a_server_takes_a_laptops_folder_with_one_command():
    ana, ben, server = setup("Ana's laptop", "Ben's laptop", "Server")
    drive = stick("KINGSTON")
    skyway, gone = ana.archive("Skyway"), ana.archive("Thrown away", "2026-02-11")
    ana.photo(skyway)
    ben.archive("Pine Flat", "2026-02-12")
    damaged = ben.archive("Cinder Ridge", "2026-02-13")
    for laptop in (ana, ben):
        laptop.keeper.choose(drive["path"])
        laptop.round()
    ana.trash.move_to_trash(gone)       # its copy stays on the drive for now
    ana.keeper.changed()
    ana.round()
    top = Path(drive["path"]) / "CryoPit backup"

    def take(folder, *more, command="import"):
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            code = server.transfer.main(["--data-dir", str(server.data), command, str(folder), *more])
        return code, said.getvalue()

    def here():
        return server.sql("SELECT site,owner FROM sites ORDER BY site")

    # First only to see. What Ana deleted stays out, as with Add on Home.
    code, said = take(ana.shelf(drive["path"]), "--owner", "ana", "--dry-run")
    assert code == 0 and "In all: 1 new" in said and "the laptop deleted them: 1" in said, said
    assert take(ana.shelf(drive["path"]), command="inspect")[0] == 0 and here() == []
    report = TMP / "ana.json"
    code, said = take(ana.shelf(drive["path"]), "--owner", "ana", "--report", str(report))
    assert code == 0 and "In all: 1 imported" in said and here() == [("Skyway", "ana")], said
    assert json.loads(report.read_text("utf-8"))["summary"] == {"imported": 1}
    assert [p.name for p in server.folder_of(skyway).rglob("*.jpg")] == ["wall.jpg"]

    # One damaged file does not stop the others, and what went wrong is said.
    [bad] = [n["file"] for n in ben.index(drive["path"])["pits"] if n["site_id"] == damaged]
    whole = (ben.shelf(drive["path"]) / bad).read_bytes()
    (ben.shelf(drive["path"]) / bad).write_bytes(whole[:200] + bytes(len(whole) - 200))
    code, said = take(ben.shelf(drive["path"]), "--owner", "ben")
    assert code == 1 and "1 error, 1 imported" in said and "damaged" in said, said
    assert here() == [("Pine Flat", "ben"), ("Skyway", "ana")]
    (ben.shelf(drive["path"]) / bad).write_bytes(whole)
    code, said = take(ben.shelf(drive["path"]), "--owner", "ben")
    assert code == 0 and "1 already, 1 imported" in said and len(here()) == 3, said

    # A pit whose ZIP someone unpacked on the way.
    ben.archive("Pine Flat", "2026-02-12", density=300, site_id=ben.sql(
        "SELECT site_id FROM sites WHERE site='Pine Flat'")[0][0])
    ben.round()
    with zipfile.ZipFile(next(ben.shelf(drive["path"]).glob("*PineFlat*.zip"))) as zf:
        zf.extractall(TMP / "by email" / "unpacked")
    code, said = take(TMP / "by email" / "unpacked", "--owner", "ben")
    assert code == 0 and "In all: 1 imported" in said, said
    assert server.sql("SELECT COUNT(*) FROM site_revisions r JOIN sites s USING(site_id)"
                      " WHERE site='Pine Flat'") == [(2,)]

    # The pits on a stick can be several people's, so one laptop is named.
    code, said = take(top, "--owner", "ana")
    assert code == 2 and said.strip().endswith(": Ana's laptop, Ben's laptop."), said
    code, said = take(drive["path"], "--owner", "ana")
    assert code == 2 and said.strip().endswith(": Ana's laptop, Ben's laptop."), said
    (TMP / "empty").mkdir()
    code, said = take(TMP / "empty", "--owner", "ana")
    assert code == 2 and "There are no pits from CryoPit in" in said, said
    assert len(here()) == 3


def test_a_copy_of_its_own_folder_further_in_is_never_written_to():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    mac.archive("Skyway")
    mac.keeper.choose(drive["path"])
    mac.round()
    backup = Path(drive["path"]) / "CryoPit backup"
    (backup / "Mac").rename(backup / "moved")
    (backup / "Old").mkdir()
    (backup / "moved").rename(backup / "Old" / "Mac")
    mac.archive("County Line")
    assert mac.round(2)["state"] == "strange"       # as with another drive of the same name
    mac.keeper.choose(drive["path"])
    assert mac.round()["state"] == "done"
    assert len(zips(backup / "Mac")) == 2 and len(zips(backup / "Old" / "Mac")) == 1


def test_a_drive_that_is_away_is_waited_for():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    mac.archive("Skyway")
    mac.keeper.choose(drive["path"])
    mac.round()
    away = Path(drive["path"]).parent / "in the bag"
    os.rename(drive["path"], away)
    DRIVES.clear()
    status = mac.round()
    assert (status["state"], status["waiting"]) == ("away", 0), "everything is safe there"
    mac.archive("County Line")
    mac.keeper._count()
    assert mac.keeper.status()["waiting"] == 1, "counted without the drive"
    assert mac.round()["state"] == "away"
    assert not Path(drive["path"]).exists(), "nothing is made where the drive was"
    mac.start()
    assert mac.round()["waiting"] == 1, "known after a restart too"
    # Back, as another drive letter.
    now = place(away)
    DRIVES.append(now)
    status = mac.round()
    assert (status["state"], status["waiting"], status["place"]["path"]) == ("done", 0, str(away))
    assert len(zips(mac.shelf(away))) == 2


def test_a_folder_on_a_drive_is_found_under_another_letter():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    inside = Path(drive["path"]) / "SnowEx" / "2027"
    inside.mkdir(parents=True)
    mac.archive("Skyway")
    mac.keeper.choose(str(inside))
    status = mac.round()
    assert (status["state"], status["place"]["name"], status["place"]["in"]) == ("done", "2027", "KINGSTON"), status
    now = Path(drive["path"]).parent / "KINGSTON (F)"
    os.rename(drive["path"], now)
    DRIVES[:] = [place(now)]
    mac.archive("County Line")
    status = mac.round()
    assert (status["state"], status["waiting"]) == ("done", 0), status
    assert Path(status["place"]["path"]) == now / "SnowEx" / "2027" and status["place"]["in"] == "KINGSTON (F)"
    assert len(zips(mac.shelf(now / "SnowEx" / "2027"))) == 2


def test_another_drive_of_the_same_name_is_left_alone():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    mac.archive("Skyway")
    mac.keeper.choose(drive["path"])
    mac.round()
    shutil.rmtree(drive["path"])
    Path(drive["path"]).mkdir()
    (Path(drive["path"]) / "holiday.jpg").write_bytes(b"x")
    status = mac.round()
    assert status["state"] == "strange", status
    assert os.listdir(drive["path"]) == ["holiday.jpg"]
    mac.keeper.choose(drive["path"])        # yes, this one
    assert mac.round()["state"] == "done"
    assert len(zips(mac.shelf(drive["path"]))) == 1


def test_a_cloud_folder_that_was_emptied_is_filled_again():
    [mac] = setup("Mac")
    cloud = place(TMP / f"cloud-{uuid.uuid4().hex[:6]}" / "iCloud Drive", "cloud")
    CLOUDS.append(cloud)
    mac.archive("Skyway")
    mac.keeper.choose(cloud["path"])
    mac.round()
    shutil.rmtree(Path(cloud["path"]) / "CryoPit backup")
    assert mac.round()["state"] == "done"
    assert len(zips(mac.shelf(cloud["path"]))) == 1
    (mac.shelf(cloud["path"]) / zips(mac.shelf(cloud["path"]))[0]).unlink()
    assert mac.round()["state"] == "done"
    assert len(zips(mac.shelf(cloud["path"]))) == 1, "a single file that went missing, too"


def test_a_cloud_service_that_kept_two_backup_folders():
    """Two laptops choose a shared folder before either sees the other's: Google
    Drive keeps both backup folders, and calls one of them "CryoPit backup (1)"."""
    a, b, lab = setup("Laptop A", "Laptop B", "Lab")
    cloud = place(TMP / f"cloud-{uuid.uuid4().hex[:6]}" / "Shared", "cloud")
    CLOUDS.append(cloud)
    main, twin = Path(cloud["path"]) / "CryoPit backup", Path(cloud["path"]) / "CryoPit backup (1)"
    a.archive("Skyway")
    a.keeper.choose(cloud["path"])
    a.round()
    os.rename(main, twin)                   # what laptop B sees, before and after
    b.archive("County Line")
    os.rename(twin, Path(cloud["path"]) / "on its way")
    b.keeper.choose(cloud["path"])
    b.round()
    os.rename(Path(cloud["path"]) / "on its way", twin)
    assert offers(a.round()) == {"Laptop B": 1} and offers(b.round()) == {"Laptop A": 1}
    a.archive("Upper Meadow")
    assert (a.round()["state"], b.round()["state"]) == ("done", "done")
    assert len(zips(twin / "Laptop A")) == 2 and len(zips(main / "Laptop B")) == 1
    assert not (main / "Laptop A").exists() and not (twin / "Laptop B").exists(), "each stays in its own"
    lab.keeper.choose(str(twin))            # and picking one of them is picking the place
    assert offers(lab.round()) == {"Laptop A": 2, "Laptop B": 1}
    assert lab.keeper.status()["place"]["path"] == cloud["path"]
    for name in ("Laptop A", "Laptop B"):
        add_all(lab, name)
    assert lab.pits() == ["County Line", "Skyway", "Upper Meadow"]


def test_a_cloud_folder_that_cannot_be_read_offline():
    """The service took the index off this disk, and the laptop is offline."""
    a, b = setup("Laptop A", "Laptop B")
    cloud = place(TMP / f"cloud-{uuid.uuid4().hex[:6]}" / "OneDrive", "cloud")
    CLOUDS.append(cloud)
    for laptop, site in ((a, "Skyway"), (b, "County Line")):
        laptop.archive(site)
        laptop.keeper.choose(cloud["path"])
        laptop.round()
    read, shelves = Path.read_text, Path(cloud["path"]) / "CryoPit backup"

    def offline(path, *args, **kw):
        if path.name == "pits.json":
            raise OSError(errno.ETIMEDOUT, os.strerror(errno.ETIMEDOUT))
        return read(path, *args, **kw)

    a.start()                               # CryoPit opens in the field
    a.archive("Upper Meadow")
    with patch.object(Path, "read_text", offline):
        status = a.round()
        assert (status["state"], status["waiting"], status["sources"]) == ("away", 1, []), status
        for keeps in (cloud["path"], str(shelves / "Laptop A")):
            try:
                a.keeper.choose(keeps)
                raise AssertionError("not while it cannot be read")
            except a.backup_folder.PlaceError as exc:
                assert str(exc) == "OneDrive could not be read. Go online, then choose it again.", exc
    assert sorted(p.name for p in shelves.iterdir() if p.is_dir()) == ["Laptop A", "Laptop B"], "no second folder"
    status = a.round()
    assert (status["state"], status["waiting"], offers(status)) == ("done", 0, {"Laptop B": 1}), (
        "online again: it goes on by itself", status)
    # A stick is another matter: there the reason is the stick.
    drive = stick("KINGSTON")
    a.keeper.choose(drive["path"])
    a.round()
    a.start()
    with patch.object(Path, "read_text", offline):
        status = a.round()
    assert status["state"] == "problem" and status["message"].startswith("KINGSTON could not be used ("), status
    assert a.round()["state"] == "done"


def test_two_laptops_of_one_name_and_a_renamed_folder():
    one, two = setup("MacBook Pro", "MacBook Pro")
    drive = stick("KINGSTON")
    for laptop, site in ((one, "Skyway"), (two, "County Line")):
        laptop.archive(site)
        laptop.keeper.choose(drive["path"])
        laptop.round()
    base = Path(drive["path"]) / "CryoPit backup"
    assert sorted(p.name for p in base.iterdir() if p.is_dir()) == ["MacBook Pro", "MacBook Pro 2"]
    os.rename(base / "MacBook Pro 2", base / "Team B")
    two.archive("Third")
    assert two.round()["state"] == "done"
    assert two.shelf(drive["path"]).name == "Team B" and len(zips(base / "Team B")) == 2
    assert offers(one.round()) == {"Team B": 2}


def test_deleting_a_pit_and_its_copy():
    mac, lab = setup("Mac", "Lab")
    drive = stick("KINGSTON")
    keep, away = mac.archive("Keep"), mac.archive("Away")
    mac.keeper.choose(drive["path"])
    mac.round()
    mac.trash.move_to_trash(away)
    mac.keeper.changed()
    assert mac.round()["pits"] == 1
    assert len(zips(mac.shelf(drive["path"]))) == 2, "Recently Deleted keeps its copy"
    assert offers(lab.round()) == {"Mac": 1}, "but it is not offered"
    mac.trash.restore(away)
    mac.round()
    assert offers(lab.round()) == {"Mac": 2}
    add_all(lab, "Mac")
    lab.keeper.choose(drive["path"])
    lab.round()
    # Deleted for good while the drive was away: the copy goes when it is back.
    DRIVES.clear()
    os.rename(drive["path"], drive["path"] + "-bag")
    mac.trash.move_to_trash(away)
    mac.trash.delete_now(away)
    mac.round()
    os.rename(drive["path"] + "-bag", drive["path"])
    DRIVES.append(drive)
    status = mac.round()
    assert len(zips(mac.shelf(drive["path"]))) == 1
    assert [n["site_id"] for n in mac.index(drive["path"])["pits"]] == [keep]
    assert offers(status) == {"Lab": 0}, "nor does the lab's copy come back"
    assert lab.pits() == ["Away", "Keep"]


def test_a_pit_deleted_for_good_and_sent_again():
    """Someone deleted it by mistake, and has the version that a colleague still had."""
    mac, ben = setup("Mac", "Ben")
    drive = stick("KINGSTON")
    pit = mac.archive("Skyway")
    mac.keeper.choose(drive["path"])
    mac.round()
    ben.round()
    add_all(ben, "Mac")
    mac.archive("Skyway", density=400, site_id=pit)
    mac.archive("County Line")
    mac.round()
    base = Path(drive["path"]) / "CryoPit backup"
    DRIVES.clear()
    os.rename(drive["path"], drive["path"] + "-bag")
    mac.trash.move_to_trash(pit)
    mac.trash.delete_now(pit)
    ben.transfer.create_transfer(TMP / "from ben.zip", pit, owner="local")
    assert mac.transfer.import_transfer(TMP / "from ben.zip", destination_owner="local")["summary"] == {"imported": 1}
    mac.keeper.changed()
    mac.round()
    os.rename(drive["path"] + "-bag", drive["path"])
    DRIVES.append(drive)
    status = mac.round()
    assert [p.name for p in base.iterdir() if p.is_dir()] == ["Mac"], "a second folder"
    assert offers(status) == {} and (status["state"], status["waiting"]) == ("done", 0)
    assert {n["site_id"]: len(n["revisions"]) for n in mac.index(drive["path"])["pits"]}[pit] == 1
    # From then on it is a pit like any other: what is newer in the folder is not replaced.
    mac.round()
    assert mac.sql("SELECT * FROM forgotten_pits") == []
    # and its copy stays while it is in Recently Deleted
    mac.trash.move_to_trash(pit)
    mac.trash.delete_now(pit)
    mac.transfer.import_transfer(TMP / "from ben.zip", destination_owner="local")
    mac.trash.move_to_trash(pit)
    mac.keeper.changed()
    mac.round()
    assert {n["site_id"]: n["deleted"] for n in mac.index(drive["path"])["pits"]}[pit] is True


def test_a_database_that_was_lost_comes_back_from_this_laptops_own_folder():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    mac.archive("Skyway")
    mac.archive("County Line")
    mac.keeper.choose(drive["path"])
    mac.round()
    for path in list(mac.data.iterdir()):
        if path.name != "backup.json":
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    mac.db.init_db()
    mac.start()
    status = mac.round()
    assert (status["pits"], status["waiting"]) == (0, 0)
    assert len(zips(mac.shelf(drive["path"]))) == 2, "an empty CryoPit empties nothing"
    [source] = status["sources"]
    assert source["mine"] and source["new"] == 2
    add_all(mac, "Mac")
    assert mac.pits() == ["County Line", "Skyway"]


def test_an_older_database_never_replaces_newer_copies():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    site_id = mac.archive("Skyway")
    mac.keeper.choose(drive["path"])
    mac.round()
    shutil.copytree(mac.data, TMP / "older")
    mac.archive("Skyway", density=400, site_id=site_id)
    mac.archive("County Line")
    mac.round()
    for name in ("cryopit.db", "exports"):      # an old full backup, restored
        path = mac.data / name
        shutil.rmtree(path) if path.is_dir() else path.unlink()
        for extra in ("cryopit.db-wal", "cryopit.db-shm"):
            (mac.data / extra).unlink(missing_ok=True)
        source = TMP / "older" / name
        shutil.copytree(source, path) if source.is_dir() else shutil.copy(source, path)
    mac.start()
    status = mac.round()
    base = Path(drive["path"]) / "CryoPit backup"
    assert sorted(p.name for p in base.iterdir() if p.is_dir()) == ["Mac", "Mac 2"]
    assert len(zips(base / "Mac")) == 2 and len(zips(base / "Mac 2")) == 1
    [source] = [s for s in status["sources"] if s["name"] == "Mac"]
    assert (source["new"], source["changed"]) == (1, 1), source
    add_all(mac, "Mac")
    assert mac.sql("SELECT COUNT(*) FROM site_revisions WHERE site_id=?", site_id) == [(2,)]
    assert mac.pits() == ["County Line", "Skyway"]
    assert mac.round()["state"] == "done" and len(zips(base / "Mac 2")) == 2


def test_a_lost_photograph_comes_back_from_the_copy():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    site_id = mac.archive("Skyway")
    photo = mac.photo(site_id)
    mac.keeper.choose(drive["path"])
    mac.round()
    data = photo.read_bytes()
    photo.unlink()
    mac.sql("UPDATE attachments SET storage_status='missing'")
    status = mac.round()
    assert (status["state"], status["waiting"]) == ("done", 0), "the copy has it"
    assert offers(status) == {"Mac": 1}
    assert add_all(mac, "Mac")["updated"] == 1
    assert photo.read_bytes() == data
    assert offers(mac.round()) == {}


def test_a_photograph_deleted_here_stays_deleted_here_and_stops_nothing():
    """The row that is left of a deleted photograph kept its pit out of the
    backup for good, and out of every later version from another laptop."""
    ana, ben = setup("Ana", "Ben")
    drive = stick("KINGSTON")
    site_id = ana.archive("Skyway")
    ana.photo(site_id), ana.photo(site_id, b"\xff\xd8\xffblurred", "blurred.jpg")
    ana.keeper.choose(drive["path"]), ana.round()
    ben.keeper.choose(drive["path"]), ben.round()
    add_all(ben, "Ana")

    ana.delete_photo(site_id, b"\xff\xd8\xffblurred")
    status = ana.round()
    assert (status["state"], status["waiting"], status["not_copied"]) == ("done", 0, []), status
    with zipfile.ZipFile(ana.shelf(drive["path"]) / zips(ana.shelf(drive["path"]))[0]) as zf:
        assert [n.rsplit("/", 1)[1] for n in zf.namelist() if n.endswith(".jpg")] == ["wall.jpg"]
    assert offers(status) == {"Ben": 0}, "Ben's copy does not bring it back"
    assert ben.round() and ben.photos(site_id) == {"wall.jpg": "stored", "blurred.jpg": "stored"}

    # What Ben does next still arrives, without the photograph
    ben.archive("Skyway", density=300, site_id=site_id)
    ben.photo(site_id, b"\xff\xd8\xffnew", "new.jpg")
    ben.round()
    assert offers(ana.round()) == {"Ben": 1}
    assert add_all(ana, "Ben")["updated"] == 1
    assert ana.photos(site_id) == {"wall.jpg": "stored", "new.jpg": "stored"}
    assert offers(ana.round()) == {"Ben": 0} and ana.keeper.status()["state"] == "done"
    # and added again by hand, it is a photograph like any other
    ana.photo(site_id, b"\xff\xd8\xffblurred", "again.jpg")
    assert ana.round()["state"] == "done" and ana.photos(site_id)["again.jpg"] == "stored"


def test_a_photograph_lost_for_good_does_not_stop_its_pit():
    """Its file was deleted before it was ever copied, and the pit was then kept
    out of the backup with all that was added later. But a copy that has the
    photograph is never replaced by one without it."""
    ana, ben = setup("Ana", "Ben")
    drive = stick("KINGSTON")
    site_id = ana.archive("Skyway")
    lost = ana.photo(site_id, b"\xff\xd8\xfflost", "lost.jpg")
    lost.unlink(), ana.photo(site_id)
    ana.keeper.choose(drive["path"])
    assert ana.round()["state"] == "done", ana.keeper.status()
    assert ana.photos(site_id) == {"lost.jpg": "missing", "wall.jpg": "stored"}, "and Home says so"

    def copied():
        [name] = zips(ana.shelf(drive["path"]))
        with zipfile.ZipFile(ana.shelf(drive["path"]) / name) as zf:
            return sorted(n.rsplit("/", 1)[1] for n in zf.namelist() if n.endswith(".jpg"))
    assert copied() == ["wall.jpg"]
    ben.keeper.choose(drive["path"]), ben.round()
    assert add_all(ben, "Ana")["added"] == 1 and ben.photos(site_id) == {"wall.jpg": "stored"}
    before = [p.stat().st_mtime_ns for p in ana.shelf(drive["path"]).iterdir()]
    ana.round(3)
    assert [p.stat().st_mtime_ns for p in ana.shelf(drive["path"]).iterdir()] == before, "copied once"

    # The file turns up again, and is copied too
    lost.write_bytes(b"\xff\xd8\xfflost")
    ana.attachment_storage.reconcile_site(site_id, "local", full=False)
    assert ana.round()["state"] == "done" and copied() == ["lost.jpg", "wall.jpg"]
    assert offers(ben.round()) == {"Ana": 1} and add_all(ben, "Ana")["updated"] == 1

    # Now the copy has both. It stays as it is when a photograph is lost here
    lost.unlink(), ana.archive("Skyway", density=300, site_id=site_id)
    status = ana.round(2)
    assert [n["message"] for n in status["not_copied"]] == [STILL_THERE]
    assert copied() == ["lost.jpg", "wall.jpg"]
    assert offers(status) == {"Ana": 1, "Ben": 0} and add_all(ana, "Ana")["updated"] == 1
    assert ana.photos(site_id) == {"lost.jpg": "stored", "wall.jpg": "stored"}
    assert ana.round()["state"] == "done" and copied() == ["lost.jpg", "wall.jpg"]

    # Unless that copy was thrown away too: then nothing is lost by a new one
    lost.unlink(), ana.archive("Skyway", density=350, site_id=site_id)
    [name] = zips(ana.shelf(drive["path"]))
    (ana.shelf(drive["path"]) / name).unlink()
    assert ana.round()["state"] == "done" and copied() == ["wall.jpg"]


def test_a_folder_moved_away_in_finder_comes_back():
    ana, ben = setup("Ana", "Ben")
    drive = stick("KINGSTON")
    site_id, other = ana.archive("Skyway"), ana.archive("County Line")
    ana.photo(site_id)
    ana.keeper.choose(drive["path"]), ana.round()
    whole = sorted(p.name for p in ana.folder_of(site_id).rglob("*"))

    def look():         # as when CryoPit starts, or the pit is opened
        ana.attachment_storage.reconcile_site(site_id, "local", full=False)
        return ana.round()

    # nothing changed since: Add brings the whole folder
    os.rename(ana.folder_of(site_id), TMP / "desktop-1")
    status = look()
    assert ana.photos(site_id) == {"wall.jpg": "missing"} and status["state"] == "done"
    assert offers(status) == {"Ana": 1} and add_all(ana, "Ana")["updated"] == 1
    assert sorted(p.name for p in ana.folder_of(site_id).rglob("*")) == whole
    assert ana.photos(site_id) == {"wall.jpg": "stored"}

    # archived without it: made again, and Add brings the photograph
    os.rename(ana.folder_of(site_id), TMP / "desktop-2")
    ana.archive("Skyway", density=300, site_id=site_id)
    assert ana.photos(site_id) == {"wall.jpg": "missing"}
    status = ana.round()
    assert [n["message"] for n in status["not_copied"]] == [STILL_THERE]
    assert add_all(ana, "Ana")["updated"] == 1 and ana.photos(site_id) == {"wall.jpg": "stored"}
    status = ana.round()
    assert (status["state"], status["waiting"], status["sources"]) == ("done", 0, []), "at once"

    # put back by hand: found, and as it was
    os.rename(ana.folder_of(site_id), TMP / "desktop-3")
    look()
    os.rename(TMP / "desktop-3", ana.folder_of(site_id))
    assert look()["sources"] == [] and ana.photos(site_id) == {"wall.jpg": "stored"}

    # another laptop's newer version makes it again too
    ben.keeper.choose(drive["path"]), ben.round(), add_all(ben, "Ana")
    ben.archive("Skyway", density=400, site_id=site_id), ben.round()
    os.rename(ana.folder_of(site_id), TMP / "desktop-4")
    look()
    assert add_all(ana, "Ben")["updated"] == 1 and ana.photos(site_id) == {"wall.jpg": "stored"}

    # and all of exports, thrown away: no pit is stuck, and the photographs come back
    shutil.rmtree(ana.data / "exports")
    ana.archive("Skyway", density=500, site_id=site_id), ana.archive("County Line", density=500, site_id=other)
    assert ana.photos(site_id) == {"wall.jpg": "missing"}
    [has_it] = [name for name, pits in offers(ana.round()).items() if pits]
    assert add_all(ana, has_it)["updated"] == 1 and ana.photos(site_id) == {"wall.jpg": "stored"}
    assert ana.round()["state"] == "done"


def test_a_recovered_pit_is_copied_at_once():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    site_id = mac.archive("Skyway")
    mac.keeper.choose(drive["path"]), mac.round()
    figures = lambda _: (b"\x89PNG\r\n\x1a\nPNG", b"%PDF-1.4\nPDF")
    with patch.object(mac.archive_lifecycle, "publish_pending", side_effect=OSError("cut off")), \
            patch.object(__import__("logging").getLogger(mac.archive_lifecycle.__name__), "exception"):
        try:
            mac.archive("Skyway", density=300, site_id=site_id)
        except AssertionError:
            pass
    [left] = mac.round()["not_copied"]
    assert "Recover it on Home" in left["message"]
    assert mac.archive_lifecycle.recover_pending(site_id, figures)["ok"]
    mac.keeper.changed()        # as after every request that saves something
    status = mac.round()
    assert (status["state"], status["not_copied"]) == ("done", []), "it said Recover for minutes after"


def test_what_is_put_right_while_a_pit_is_copied_counts():
    [ana] = setup("Ana")
    drive = stick("KINGSTON")
    ana.archive("Skyway"), ana.keeper.choose(drive["path"])
    create = ana.transfer.create_transfer

    def just_too_early(*args, **kwargs):
        ana.transfer.create_transfer = create
        ana.keeper.changed()        # Recover is pressed at this very moment
        raise ana.transfer.TransferError("Its last change is not finished.")
    ana.transfer.create_transfer = just_too_early
    status = ana.round()
    assert [p["message"] for p in status["not_copied"]] == ["Its last change is not finished."]
    assert ana.round()["state"] == "done", "not five minutes later"


def test_a_pit_that_cannot_be_copied_says_why_and_stops_no_other():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    bad, _ = mac.archive("Skyway"), mac.archive("County Line")
    mac.photo(bad).write_bytes(b"\xff\xd8\xffturned in Preview")
    mac.keeper.choose(drive["path"])
    status = mac.round()
    assert (status["state"], status["waiting"]) == ("problem", 1), status
    [left] = status["not_copied"]
    assert left["site"] == "Skyway" and left["message"].startswith(
        "Skyway20260210 has a photo that was changed outside CryoPit"), left
    assert zips(mac.shelf(drive["path"])) == ["WY2026_CountyLine20260210_20260210.zip"]


def test_a_full_drive_says_so_and_keeps_what_fitted():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    for n in range(4):
        mac.archive(f"Pit {n}")
    mac.keeper.choose(drive["path"])
    room = iter([10 ** 9, 10 ** 9])
    usage = lambda path: types.SimpleNamespace(free=next(room, 10 ** 6))  # noqa: E731
    with patch.object(mac.backup_folder.shutil, "disk_usage", usage):
        status = mac.round()
    assert (status["state"], status["waiting"]) == ("problem", 2), status
    assert status["message"] == "KINGSTON is full. Make room on it, or choose another place."
    assert len(mac.index(drive["path"])["pits"]) == 2, "what fitted is in the index"
    assert mac.round()["state"] == "done"


def test_a_drive_pulled_out_while_copying():
    [mac] = setup("Mac")
    for n in range(3):
        mac.archive(f"Pit {n}")
    for moment in range(1, 9):
        drive = stick("KINGSTON")
        mac.keeper.choose(drive["path"])
        real, count = os.replace, [0]

        def pulled(src, dst):
            if str(dst).startswith(drive["path"]):
                count[0] += 1
                if count[0] == moment:
                    pull(drive)
                    raise OSError(errno.EIO, "Input/output error")
            return real(src, dst)
        with patch.object(os, "replace", pulled):
            status = mac.round()
        out = Path(drive["path"] + "-out")
        if not out.exists():
            assert status["state"] == "done"
            break
        assert status["state"] == "away", (moment, status)
        for name in zips(out / "CryoPit backup" / "Mac"):
            mac.transfer.verify_transfer(out / "CryoPit backup" / "Mac" / name)
        plug(drive)
        status = mac.round()
        assert (status["state"], status["waiting"]) == ("done", 0), (moment, status)
        assert len(zips(mac.shelf(drive["path"]))) == 3 and not list(mac.shelf(drive["path"]).glob("~*"))
        DRIVES.clear()
    assert moment > 3

    # It can still seem to be there for a moment. That is no problem to report.
    drive = stick("KINGSTON")
    mac.keeper.choose(drive["path"])
    mac.backup_folder.GOING = 5

    def going(src, dst):
        if str(dst).startswith(drive["path"]):
            threading.Timer(0.3, pull, [drive]).start()
            raise OSError(errno.ENXIO, "Device not configured")
        return real(src, dst)
    with patch.object(os, "replace", going):
        assert mac.round()["state"] == "away"


def test_a_drive_pulled_out_while_adding():
    mac, lab = setup("Mac", "Lab")
    drive = stick("KINGSTON")
    for n in range(5):
        mac.archive(f"Pit {n}", date=f"2026-02-1{n}")
    mac.keeper.choose(drive["path"])
    mac.round()
    lab.round()
    real, reads = shutil.copyfile, []

    def add(broken, then):
        """Add all, with an error at the second file that is read."""
        def reading(src, dst):
            reads.append(src)
            if len(reads) == 2:
                then()
                raise OSError(broken, os.strerror(broken))
            return real(src, dst)
        reads.clear()
        with patch.object(shutil, "copyfile", reading):
            return add_all(lab, "Mac")

    # Pulled out: it stops there, and offers the rest when the drive is back.
    lab.backup_folder.GOING = 5
    added = add(errno.ENXIO, lambda: threading.Timer(0.3, pull, [drive]).start())
    assert (added["added"], added["of"], added["gone"], added["left_out"]) == (1, 5, "KINGSTON", []), added
    assert len(reads) == 2 and lab.keeper.status()["sources"] == []
    plug(drive)
    assert offers(lab.round()) == {"Mac": 4}
    # One file that cannot be read on a drive that is there stops no other.
    lab.backup_folder.GOING = 0
    added = add(errno.EIO, lambda: None)
    assert (added["added"], added["gone"], len(added["left_out"])) == (3, "", 1), added
    assert added["left_out"][0]["message"] == lab.backup_folder.UNREAD
    assert offers(lab.keeper.status()) == {"Mac": 1}
    assert add_all(lab, "Mac")["added"] == 1 and lab.pits() == mac.pits()


def test_a_damaged_or_missing_index_loses_nothing():
    mac, new = setup("Mac", "New laptop")
    drive = stick("KINGSTON")
    for n in range(3):
        mac.archive(f"Pit {n}")
    mac.keeper.choose(drive["path"])
    mac.round()
    index = mac.shelf(drive["path"]) / "pits.json"
    whole = index.read_bytes()
    for damage in (b"", whole[:200], b"\x00" * 500, b"[1,2]", None):
        index.unlink() if damage is None else index.write_bytes(damage)
        new.start()
        assert offers(new.round()) == {"Mac": 3}, damage
        assert mac.round()["state"] == "done", damage
        assert mac.shelf(drive["path"]).name == "Mac" and len(mac.index(drive["path"])["pits"]) == 3
    # The drive went between a pit's file and the index: the file counts.
    index.write_bytes(whole)
    [[site_id]] = mac.sql("SELECT site_id FROM sites WHERE site='Pit 0'")
    mac.archive("Pit 0", density=444, site_id=site_id)
    mac.archive("Pit 9")
    mac.round()
    index.write_bytes(whole)
    new.start()
    assert offers(new.round()) == {"Mac": 4}
    add_all(new, "Mac")
    assert new.sql("SELECT COUNT(*) FROM site_revisions WHERE site_id=?", site_id) == [(2,)]


def test_nothing_in_a_folder_from_elsewhere_is_taken_on_trust():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    shelf = Path(drive["path"]) / "CryoPit backup" / "Evil"
    shelf.mkdir(parents=True)
    good = {"site_id": str(uuid.uuid4()), "pit_id": "P", "folder": "WY2026_P_20260101", "site": "S",
            "revisions": [str(uuid.uuid4())], "photos": [], "file": "a.zip", "size": 3, "payload": 1}
    bad = [{**good, "file": "../../../secret.zip"}, {**good, "file": "C:\\x.zip"}, {**good, "folder": "../x"},
           {**good, "site_id": "../x"}, {**good, "revisions": []}, {**good, "size": "x"}, 5, None, [],
           {**good, "photos": [1]}, {**good, "photos": [["sheet", "x", {}, None]]}, {**good, "pit_id": ""}]
    (shelf / "a.zip").write_bytes(b"abc")
    (shelf / "pits.json").write_text(json.dumps(
        {"format": mac.backup_files.FORMAT, "writer": "w", "installation": "i", "pits": bad}), "utf-8")
    status = mac.round()
    assert offers(status) == {"Evil": 0}, status
    (shelf / "pits.json").write_text(json.dumps(
        {"format": mac.backup_files.FORMAT, "writer": "w", "installation": "i", "pits": [good]}), "utf-8")
    assert offers(mac.round()) == {"Evil": 1}
    added = add_all(mac, "Evil")
    assert added["added"] == 0 and "damaged" in added["left_out"][0]["message"], added
    assert mac.pits() == []
    (shelf / "pits.json").write_text(json.dumps({"format": "cryopit-backup-folder-v9", "pits": [good]}), "utf-8")
    assert mac.round()["sources"] == [], "a newer CryoPit's folder is left alone"


def test_pits_that_cannot_be_added_say_why():
    mac, lab = setup("Mac", "Lab")
    drive = stick("KINGSTON")
    both = mac.archive("Both")
    mac.archive("Same name", pid="PIT1")
    mac.keeper.choose(drive["path"])
    mac.round()
    lab.archive("Another", pid="PIT1", date="2026-02-02")
    lab.round()
    assert add_all(lab, "Mac")["added"] == 1
    mac.archive("Both", density=300, site_id=both)
    lab.archive("Both", density=400, site_id=both)
    mac.round()
    [source] = lab.round()["sources"]
    assert (source["new"], source["changed"]) == (0, 0)
    assert {b["site"]: b["message"] for b in source["blocked"]} == {
        "Both": "Changed here and in the copy.",
        "Same name": "Pit ID PIT1 is already used here, by another pit of 2026-02-02."}


def test_a_file_that_is_still_arriving_is_not_offered():
    mac, lab = setup("Mac", "Lab")
    cloud = place(TMP / f"cloud-{uuid.uuid4().hex[:6]}" / "OneDrive", "cloud")
    CLOUDS.append(cloud)
    mac.archive("Skyway")
    mac.archive("County Line")
    mac.keeper.choose(cloud["path"])
    mac.round()
    shelf = mac.shelf(cloud["path"])
    [first, second] = zips(shelf)
    whole = (shelf / second).read_bytes()
    (shelf / first).rename(shelf / "waiting")
    (shelf / second).write_bytes(whole[:1000])
    lab.keeper.choose(cloud["path"])
    [source] = lab.round()["sources"]
    assert (source["new"], source["arriving"]) == (0, 2), source
    (shelf / second).write_bytes(whole)
    [source] = lab.round()["sources"]
    assert (source["new"], source["arriving"]) == (1, 1), source


def test_hiding_what_another_laptop_offers():
    mac, lab = setup("Mac", "Lab")
    drive = stick("KINGSTON")
    mac.archive("Skyway")
    mac.keeper.choose(drive["path"])
    mac.round()
    [source] = lab.round()["sources"]
    assert not source["hidden"]
    lab.keeper.hide(source["id"])
    assert lab.keeper.status()["sources"][0]["hidden"]
    lab.start()
    assert lab.round()["sources"][0]["hidden"], "after a restart as well"
    mac.archive("County Line")
    mac.round()
    assert not lab.round()["sources"][0]["hidden"], "until there is something new"


def test_places_that_cannot_be_used_say_why():
    [mac] = setup("Mac")
    error = mac.backup_folder.PlaceError
    for path in (str(TMP / "nowhere"), "relative", str(mac.data), str(mac.data / "exports")):
        try:
            mac.keeper.choose(path)
        except error as exc:
            assert str(exc) in ("That folder is not there any more.",
                                "Choose a place outside CryoPit-data. A copy in there is lost with it."), exc
        else:
            raise AssertionError(path)
    drive = stick("KINGSTON")
    mac.archive("Skyway")
    mac.keeper.choose(drive["path"])
    mac.round()
    # Picking the backup itself, or a folder in it, means the place it is in.
    for path in (Path(drive["path"]) / "CryoPit backup", mac.shelf(drive["path"])):
        mac.keeper.choose(str(path))
        assert mac.keeper.status()["place"]["path"] == drive["path"]
    if os.name != "nt" and os.geteuid() != 0:
        locked = place(TMP / f"locked-{uuid.uuid4().hex[:6]}" / "LOCKED")
        os.chmod(locked["path"], 0o500)
        DRIVES.append(locked)
        try:
            mac.keeper.choose(locked["path"])
        except error as exc:
            assert str(exc) == ("CryoPit may not write to LOCKED. Check that it is not locked, or choose "
                                "another place."), exc
        else:
            raise AssertionError("a locked drive was taken")
        finally:
            os.chmod(locked["path"], 0o700)
        assert mac.keeper.status()["place"]["path"] == drive["path"], "the place stays the one it was"
    mac.keeper.choose(None)
    assert mac.round()["state"] == "off" and len(zips(mac.shelf(drive["path"]))) == 1


def test_another_place_chosen_while_copying():
    [mac] = setup("Mac")
    first, second = stick("ONE"), stick("TWO")
    for n in range(4):
        mac.archive(f"Pit {n}")
    mac.keeper.choose(first["path"])
    copy, count = mac.keeper._copy, [0]

    def meanwhile(*args):
        count[0] += 1
        if count[0] == 2:
            mac.keeper.choose(second["path"])
        return copy(*args)
    mac.keeper._copy = meanwhile
    mac.round()
    mac.keeper._copy = copy
    status = mac.round()
    assert (status["state"], status["waiting"], status["place"]["name"]) == ("done", 0, "TWO")
    assert len(zips(mac.shelf(second["path"]))) == 4
    mac.keeper.choose(first["path"])
    assert mac.round()["waiting"] == 0 and len(zips(mac.shelf(first["path"]))) == 4


def test_a_renamed_pit_leaves_no_second_file():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    site_id = mac.archive("Skyway")
    mac.keeper.choose(drive["path"])
    mac.round()
    mac.archive("Skyway West", site_id=site_id)
    mac.round()
    assert zips(mac.shelf(drive["path"])) == ["WY2026_SkywayWest20260210_20260210.zip"]


def test_a_pit_id_that_changes_only_its_capitals():
    """On most disks of a Mac or a PC both names are one file: the new copy was
    written, and then removed as the old one, while Home said it was backed up."""
    ana, ben = setup("Ana", "Ben")
    drive = stick("KINGSTON")
    site_id = ana.archive("Skyway", pid="ridge")
    ana.photo(site_id)
    ana.keeper.choose(drive["path"]), ana.round()
    ben.keeper.choose(drive["path"]), ben.round(), add_all(ben, "Ana")
    ana.archive("Skyway", pid="RIDGE", site_id=site_id)
    status, shelf = ana.round(), ana.shelf(drive["path"])
    assert status["state"] == "done" and len(zips(shelf)) == 1, zips(shelf)
    assert [p["file"] for p in ana.index(drive["path"])["pits"]] == zips(shelf)
    assert offers(ben.round()) == {"Ana": 1} and add_all(ben, "Ana")["updated"] == 1
    assert ben.sql("SELECT pit_id FROM sites") == [("RIDGE",)]
    assert ben.photos(site_id) == {"wall.jpg": "stored"} and ben.round()["state"] == "done"
    assert [p.name for p in (ben.data / "exports").iterdir() if not p.name.startswith(".")] == [
        ben.folder_of(site_id).name]


def test_two_photographs_whose_names_differ_only_in_capitals():
    """A photograph is named after its pit. Ben had corrected ridge to RIDGE, and
    its date, both added a first photograph, and on most disks of a Mac or a PC
    one was written over the other."""
    ana, ben = setup("Ana", "Ben")
    drive = stick("KINGSTON")
    site_id = ana.archive("Skyway", pid="ridge")
    ana.keeper.choose(drive["path"]), ana.round()
    ben.keeper.choose(drive["path"]), ben.round(), add_all(ben, "Ana")
    ben.archive("Skyway", pid="RIDGE", date="2026-02-11", site_id=site_id)
    ben.photo(site_id, b"\xff\xd8\xffof Ben", "RIDGE_pitwall_01.jpg"), ben.round()
    ana.photo(site_id, b"\xff\xd8\xffof Ana", "ridge_pitwall_01.jpg"), ana.round()
    assert add_all(ana, "Ben")["updated"] == 1
    said = ana.photos(site_id)
    assert len(said) == 2 and len({name.lower() for name in said}) == 2, said
    kept = {p.read_bytes() for p in (ana.folder_of(site_id) / "uploads").rglob("*.jpg")}
    assert kept == {b"\xff\xd8\xffof Ana", b"\xff\xd8\xffof Ben"}, kept
    assert ana.round()["state"] == "done"


def test_a_photograph_arrives_though_the_old_pit_id_is_used_again():
    """A pit was renamed here, and its old Pit ID given to another. Its laptop
    still has it under the old one, with a new photograph: only that comes."""
    ana, ben = setup("Ana", "Ben")
    drive = stick("KINGSTON")
    site_id = ben.archive("Skyway", pid="PIT1")
    ben.keeper.choose(drive["path"]), ben.round()
    ana.keeper.choose(drive["path"]), ana.round(), add_all(ana, "Ben")
    ana.archive("Skyway", site_id=site_id, pid="PIT2"), ana.archive("County Line", pid="PIT1")
    ben.photo(site_id), ben.round()
    status = ana.round()
    [source] = [s for s in status["sources"] if s["name"] == "Ben"]
    assert (source["changed"], source["blocked"]) == (1, []), source
    assert add_all(ana, "Ben")["updated"] == 1 and ana.photos(site_id) == {"wall.jpg": "stored"}
    assert sorted(ana.sql("SELECT site,pit_id FROM sites")) == [("County Line", "PIT1"), ("Skyway", "PIT2")]


def test_two_pit_ids_with_one_folder_name():
    ana, ben = setup("Ana", "Ben")
    drive = stick("KINGSTON")
    ana.archive("Skyway", pid="Pit 1"), ben.archive("County Line", pid="Pit_1")
    for one in (ana, ben, ana):
        one.keeper.choose(drive["path"]), one.round()
    [source] = ana.keeper.status()["sources"]
    assert [b["message"] for b in source["blocked"]] == [
        "Its folder would have the same name as that of pit Pit 1 here. Change one of the two Pit IDs."]


def test_restore_brings_back_everything_at_once():
    """This computer's own backup has the pits of other laptops too. After a
    loss they come from there, with one press, and not laptop by laptop."""
    ana, ben = setup("Ana", "Ben")
    drive = stick("KINGSTON")
    ana.archive("Skyway"), ben.archive("County Line")
    ben.keeper.choose(drive["path"]), ben.round()
    ana.keeper.choose(drive["path"]), ana.round(), add_all(ana, "Ben"), ana.round()
    for path in list(ana.data.iterdir()):
        if path.name != "backup.json":
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    ana.db.init_db(), ana.start()
    assert offers(ana.round()) == {"Ana": 2, "Ben": 0}
    added = add_all(ana, "Ana")
    assert (added["added"], added["mine"]) == (2, True) and ana.pits() == ["County Line", "Skyway"]


def test_only_the_database_was_lost():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    site_id = mac.archive("Skyway")
    mac.photo(site_id)
    mac.keeper.choose(drive["path"]), mac.round()
    for path in mac.data.glob("cryopit.db*"):
        path.unlink()
    mac.db.init_db(), mac.start(), mac.round()
    assert add_all(mac, "Mac")["added"] == 1, "its own folder, still in exports, is no obstacle"
    assert mac.photos(site_id) == {"wall.jpg": "stored"} and mac.round()["state"] == "done"


def test_a_zip_that_is_not_one_of_cryopits_stops_no_other():
    ana, ben = setup("Ana", "Ben")
    drive = stick("KINGSTON")
    odd = ana.archive("Odd")
    ana.archive("Skyway")
    ana.keeper.choose(drive["path"]), ana.round()
    [path] = [ana.shelf(drive["path"]) / p["file"] for p in ana.index(drive["path"])["pits"]
              if p["site_id"] == odd]
    real = ben.transfer._check_photos

    def check(record):
        return real(record) if record["site_id"] != odd else {}["what no check thought of"]
    with patch.object(ben.transfer, "_check_photos", check):
        ben.keeper.choose(drive["path"]), ben.round()
        added = add_all(ben, "Ana")
    assert path.exists() and added["added"] == 1 and ben.pits() == ["Skyway"]
    assert [x["message"] for x in added["left_out"]] == [
        "This ZIP was changed after CryoPit made it (its record is not whole). "
        "Copy it again from where it was made."]
    assert ben.keeper.status()["wishes"] == [] and ben.keeper.status()["adding"] is None


def test_the_thread_does_it_by_itself():
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    mac.backup_folder.LOOK = mac.backup_folder.SETTLE = 0.05
    drives, unlucky = mac.backup_places.drives, [OSError("the list of drives could not be read")]

    def once_unlucky():
        if unlucky:
            raise unlucky.pop()
        return drives()
    mac.backup_places.drives = once_unlucky     # an error does not end the thread
    mac.keeper.start()
    mac.keeper.choose(drive["path"])
    mac.archive("Skyway")
    for _ in range(200):
        mac.backup_folder.time.sleep(0.05)
        status = mac.keeper.status()
        if status["pits"] == 1 and status["state"] == "done":
            break
    mac.keeper.round = mac.keeper._count = sys.exit     # ends the thread
    assert (len(zips(mac.shelf(drive["path"]))), status["waiting"]) == (1, 0), status


def test_backed_up_is_said_only_when_it_is():
    """At every moment between archiving and the copy being on the drive."""
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    mac.archive("Skyway")
    mac.keeper.choose(drive["path"])
    assert mac.round()["state"] == "done"
    said = []
    look = mac.backup_files.put_json

    def slow_drive(*args, **kwargs):
        said.append(mac.keeper.status()["state"])
        return look(*args, **kwargs)

    mac.archive("County Line")
    assert mac.keeper.status()["state"] == "copying", "from the moment it is archived"
    with patch.object(mac.backup_folder.BackupFolder, "_where", autospec=True,
                      side_effect=mac.backup_folder.BackupFolder._where) as where, \
            patch.object(mac.backup_files, "put_json", slow_drive):
        where.side_effect = lambda keeper, place, make=True, go=where.side_effect: (
            said.append(keeper.status()["state"]), go(keeper, place, make))[1]
        status = mac.round()
    assert len(said) > 1 and set(said) == {"copying"}, said
    assert (status["state"], status["waiting"]) == ("done", 0), status
    # A round with nothing to do says nothing else in between.
    with patch.object(mac.backup_folder.BackupFolder, "_where", autospec=True) as where:
        where.side_effect = lambda keeper, place, make=True: (
            said.append(keeper.status()["state"]) or (None, "away"))
        mac.keeper.round()
    assert said[-1] == "done", said


def everything(folder):
    """Each file and folder in there, with its size and when it was written."""
    return {str(p.relative_to(folder)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in Path(folder).rglob("*")}


def by_hand(name):
    """A laptop with Back up automatically turned off."""
    [laptop] = setup(name)
    laptop.keeper.automatic(False)
    laptop.keeper.round()
    return laptop


def test_without_auto_backup_a_stick_is_only_looked_at():
    """Ana plugs the stick in for something else: nothing on it changes."""
    ana = by_hand("Ana")
    first = ana.archive("Skyway")
    drive = stick("KINGSTON")
    before = everything(drive["path"])
    ana.round(2)
    assert everything(drive["path"]) == before == {}, "nor before a place was chosen"
    ana.keeper.choose(drive["path"])
    assert ana.keeper.status()["state"] == "copying"
    status = ana.round()
    assert (status["state"], status["waiting"], status["auto"]) == ("done", 0, False), status
    before = everything(drive["path"])
    assert len(zips(ana.shelf(drive["path"]))) == 1, "choosing the place makes the first copy"

    ana.archive("Skyway", density=300, site_id=first)
    ana.archive("County Line")
    assert ana.keeper.status()["state"] != "copying", "nothing is about to be copied, so it is not said"
    for _ in range(2):
        status = ana.round()
        assert (status["state"], status["waiting"]) == ("done", 2), status
        pull(drive)
        status = ana.round()
        assert (status["state"], status["waiting"]) == ("away", 2), status
        plug(drive)
    ana.start()                     # and CryoPit is closed and opened again
    assert ana.keeper.auto is False, "the switch stays as it was left"
    ana.keeper._drives = None
    ana.keeper._look()
    assert (ana.keeper.status()["state"], ana.keeper.status()["waiting"]) == ("done", 2)
    assert everything(drive["path"]) == before, "the stick stays as it is"

    ana.keeper.now()
    assert ana.keeper.status()["state"] == "copying", "said at once"
    status = ana.round()
    assert (status["state"], status["waiting"]) == ("done", 0), status
    assert len(zips(ana.shelf(drive["path"]))) == 2


def test_back_up_now_with_the_stick_away_is_not_kept_for_later():
    ana = by_hand("Ana")
    ana.archive("Skyway")
    drive = stick("KINGSTON")
    try:
        ana.keeper.now()
        raise AssertionError("there is no place yet")
    except ana.backup_folder.PlaceError as exc:
        assert str(exc) == "Choose a place first."
    ana.keeper.choose(drive["path"])
    ana.round()
    ana.archive("County Line")
    ana.round()
    pull(drive)
    ana.keeper.now()
    assert ana.round()["state"] == "away"
    before = everything(drive["path"] + "-out")
    plug(drive)
    status = ana.round(2)
    assert (status["state"], status["waiting"]) == ("done", 1), status
    assert everything(drive["path"]) == before, "it comes back for something else, perhaps"
    # Pulled out in the middle: the rest waits for the next press as well.
    ana.archive("Mores Creek")
    copy = ana.backup_folder.BackupFolder._copy

    def pulled(keeper, *args):
        pull(drive)
        return copy(keeper, *args)
    with patch.object(ana.backup_folder.BackupFolder, "_copy", pulled):
        ana.keeper.now()
        assert ana.round()["state"] == "away"
    plug(drive)
    status = ana.round(2)
    assert (status["state"], status["waiting"]) == ("done", 2), status
    ana.keeper.now()
    assert ana.round()["waiting"] == 0 and len(zips(ana.shelf(drive["path"]))) == 3


def test_the_switch_counts_at_once():
    """On, what waited is copied. Off, copying stops after the pit it is at."""
    ana = by_hand("Ana")
    drive = stick("KINGSTON")
    ana.keeper.choose(drive["path"])
    ana.round()
    for site in ("Skyway", "County Line", "Mores Creek"):
        ana.archive(site)
    assert ana.round()["waiting"] == 3
    copy, folder = ana.backup_folder.BackupFolder._copy, ana.shelf(drive["path"])

    def turned_off(keeper, *args):
        done = copy(keeper, *args)
        keeper.automatic(False)
        return done
    with patch.object(ana.backup_folder.BackupFolder, "_copy", turned_off):
        ana.keeper.automatic(True)
        assert ana.keeper.status()["state"] == "copying", "said at once"
        ana.keeper.round()
    status = ana.keeper.status()
    assert (status["auto"], status["state"], status["waiting"]) == (False, "done", 2), status
    before = everything(drive["path"])
    assert len(zips(folder)) == 1 and ana.round(2)["waiting"] == 2
    assert everything(drive["path"]) == before, "and nothing more is copied"

    # Back up now is somebody's wish: it is finished, whatever the switch says meanwhile.
    with patch.object(ana.backup_folder.BackupFolder, "_copy", turned_off):
        ana.keeper.now()
        ana.keeper.round()
    status = ana.keeper.status()
    assert (status["auto"], status["waiting"], len(zips(folder))) == (False, 0, 3), status
    ana.archive("Banner Summit")
    assert ana.round()["waiting"] == 1
    ana.keeper.automatic(True)
    status = ana.round()
    assert (status["auto"], status["state"], status["waiting"]) == (True, "done", 0), status
    assert len(zips(folder)) == 4

    # Changed just before its copy, which is then left for the next round. Turned off
    # by then, it waits.
    site_id = ana.archive("Long Draw")

    def changed(keeper, *args):
        ana.archive("Long Draw", density=310, site_id=site_id)
        return copy(keeper, *args)
    with patch.object(ana.backup_folder.BackupFolder, "_copy", changed):
        ana.keeper.round()
    assert ana.keeper.status()["state"] == "copying"
    ana.keeper.automatic(False)
    status = ana.round(2)
    assert (status["auto"], status["state"], status["waiting"]) == (False, "done", 1), status


def test_the_switch_and_what_went_wrong():
    """It never leaves a promise standing that is not true any more."""
    [ana] = setup("Ana")
    drive = stick("KINGSTON")
    ana.keeper.choose(drive["path"])
    ana.round()
    ana.archive("Skyway")
    with patch.object(ana.transfer, "create_transfer", side_effect=RuntimeError("no figure")):
        [left] = ana.round()["not_copied"]
        assert left["message"] == "It could not be copied. CryoPit tries again."
        ana.keeper.automatic(False)
        status = ana.round()
        assert (status["state"], status["waiting"], status["not_copied"]) == ("done", 1, []), status
        ana.keeper.now()
        [left] = ana.round()["not_copied"]
        assert left["message"] == "It could not be copied. Press Back up now to try again."
    ana.keeper.automatic(True)
    status = ana.round()
    assert (status["state"], status["waiting"], status["not_copied"]) == ("done", 0, []), "tried again at once"

    # A full stick is still full when the switch is turned off.
    ana.archive("County Line")
    with patch.object(ana.backup_folder.shutil, "disk_usage", return_value=types.SimpleNamespace(free=0)):
        said = ana.round()["message"]
    assert said == "KINGSTON is full. Make room on it, or choose another place."
    ana.keeper.automatic(False)
    status = ana.round()
    assert (status["state"], status["message"], status["waiting"]) == ("problem", said, 1), status


def test_without_auto_backup_what_went_wrong_stays_until_the_next_try():
    ana = by_hand("Ana")
    ana.archive("Skyway")
    drive = stick("KINGSTON")
    full = patch.object(ana.backup_folder.shutil, "disk_usage", return_value=types.SimpleNamespace(free=0))
    with full:
        ana.keeper.choose(drive["path"])
        status = ana.round()
    said = "KINGSTON is full. Make room on it, or choose another place."
    assert (status["state"], status["message"]) == ("problem", said), status
    status = ana.round(2)           # a look does not take it away
    assert (status["state"], status["message"], status["waiting"]) == ("problem", said, 1), status
    ana.keeper.now()
    status = ana.round()
    assert (status["state"], status["message"], status["waiting"]) == ("done", None, 0), status

    # A look that fails says why, and only until the next one that works.
    ana.archive("County Line")
    with patch.object(ana.backup_folder.BackupFolder, "_my_folder", side_effect=PermissionError(errno.EACCES, "no")):
        assert ana.round()["state"] == "problem"
    status = ana.round()
    assert (status["state"], status["waiting"]) == ("done", 1), status

    # One pit that cannot be copied is told apart from those that only wait.
    make = ana.transfer.create_transfer

    def broken(made, site_id, **kwargs):
        raise RuntimeError("no figure")
    with patch.object(ana.transfer, "create_transfer", broken):
        ana.keeper.now()
        status = ana.round()
    [left] = status["not_copied"]
    assert (status["state"], left["site"], left["message"]) == (
        "problem", "County Line", "It could not be copied. Press Back up now to try again."), status
    ana.archive("Mores Creek")
    status = ana.round()
    assert (status["state"], status["waiting"], len(status["not_copied"])) == ("done", 2, 1), status
    assert ana.transfer.create_transfer is make
    ana.keeper.now()
    status = ana.round()
    assert (status["state"], status["waiting"], status["not_copied"]) == ("done", 0, []), status


def test_without_auto_backup_pits_of_others_are_added_and_wait():
    ana = by_hand("Ana")
    ana.archive("Skyway")
    drive = stick("KINGSTON")
    ana.keeper.choose(drive["path"])
    ana.round()
    ben = Computer("Ben")
    ben.archive("County Line")
    ben.keeper.choose(drive["path"])
    assert ben.round()["waiting"] == 0
    assert offers(ana.round())["Ben"] == 1
    before = everything(drive["path"])
    assert add_all(ana, "Ben")["added"] == 1
    status = ana.round()
    assert (len(ana.pits()), status["state"], status["waiting"]) == (2, "done", 1), status
    assert everything(drive["path"]) == before
    ana.keeper.now()
    assert ana.round()["waiting"] == 0 and len(zips(ana.shelf(drive["path"]))) == 2


def test_without_auto_backup_a_folder_that_was_emptied_stays_empty():
    ana = by_hand("Ana")
    ana.archive("Skyway")
    cloud = place(TMP / f"cloud-{uuid.uuid4().hex[:6]}" / "OneDrive", "cloud")
    CLOUDS.append(cloud)
    ana.keeper.choose(cloud["path"])
    assert ana.round()["waiting"] == 0
    shutil.rmtree(ana.shelf(cloud["path"]).parent)
    status = ana.round(2)
    assert (status["state"], status["waiting"]) == ("done", 1), "and its pit is not called backed up"
    assert everything(cloud["path"]) == {}
    ana.keeper.now()
    assert ana.round()["waiting"] == 0 and len(zips(ana.shelf(cloud["path"]))) == 1


def test_a_copy_that_is_gone_is_not_called_backed_up():
    """Its ZIP was deleted from the stick, and a new one cannot be made."""
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    skyway = mac.archive("Skyway")
    mac.archive("County Line")
    mac.keeper.choose(drive["path"])
    assert mac.round()["waiting"] == 0
    [copy] = mac.shelf(drive["path"]).glob("*Skyway*.zip")
    copy.unlink()
    make = mac.transfer.create_transfer

    def broken(made, site_id, **kwargs):
        if site_id == skyway:
            raise RuntimeError("no figure")
        return make(made, site_id, **kwargs)
    with patch.object(mac.transfer, "create_transfer", broken):
        status = mac.round()
        assert (status["state"], status["waiting"]) == ("problem", 1), status
        assert [p["site"] for p in status["not_copied"]] == ["Skyway"]
        mac.archive("Mores Creek")          # another that is copied does not hide it
        status = mac.round()
        assert (status["state"], status["waiting"]) == ("problem", 1), status
    mac.keeper.changed()
    status = mac.round()
    assert (status["state"], status["waiting"]) == ("done", 0), status
    assert len(zips(mac.shelf(drive["path"]))) == 3


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]

if __name__ == "__main__":
    import traceback
    failed = 0
    wanted = sys.argv[1:]
    try:
        for test in TESTS:
            if wanted and not any(w in test.__name__ for w in wanted):
                continue
            try:
                test()
                print("PASS", test.__name__)
            except Exception:
                failed += 1
                print("FAIL", test.__name__)
                traceback.print_exc()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print(f"{len(TESTS) - failed} passed, {failed} failed")
    raise SystemExit(1 if failed else 0)
