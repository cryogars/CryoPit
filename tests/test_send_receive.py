"""Pits by email: the file to send (cryopit/send.py), what arrives and how
(cryopit/receive.py), and the choice when a pit was changed on both sides.

Run:  python3 tests/test_send_receive.py
"""
from __future__ import annotations

import contextlib
import errno
import io
import json
import os
import random
import shutil
import sys
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_backup_folder import TMP, add_all, offers, setup, stick, zips    # noqa: E402

JPG = b"\xff\xd8\xff"


def folder(name):
    path = TMP / f"mail-{random.getrandbits(40):x}" / name
    path.parent.mkdir()
    return path


def send(computer, *site_ids, **how):
    """What Send a copy on Home downloads."""
    path = folder("made.zip")
    made = computer.send.write(path, site_ids or None, owner="local", made_on=computer.name,
                               db_path=computer.keeper.db, export_dir=computer.keeper.exports, **how)
    named = path.with_name(made["name"])
    path.rename(named)
    return named, made


def outbox(computer):
    return {"db_path": computer.keeper.db, "export_dir": computer.keeper.exports}


def own(computer, site_id):
    """A pit's own file, by itself."""
    path = folder(f"{computer.folder_of(site_id).name}.zip")
    computer.transfer.create_transfer(path, site_id, owner="local", made_on=computer.name, **outbox(computer))
    return path


def arrive(computer, files, owner="local"):
    """What the browser does with what was chosen or dropped: {name: bytes}."""
    if isinstance(files, Path):
        files = {files.name: files.read_bytes()} if files.is_file() else {
            f"{files.name}/{p.relative_to(files).as_posix()}": p.read_bytes()
            for p in sorted(files.rglob("*")) if p.is_file()}
    arrivals = computer.receive.Arrivals(**outbox(computer))
    key, whole, at = arrivals.open(owner), b"".join(files.values()), 0
    while at < len(whole):
        size = random.randint(1, max(1, len(whole) // 3))
        arrivals.take(owner, key, at, io.BytesIO(whole[at:at + size]))
        if random.random() < 0.3:           # the answer was lost: the piece comes again
            arrivals.take(owner, key, at, io.BytesIO(whole[at:at + size]))
        at += size
    found = arrivals.look(owner, key, [[name, len(data)] for name, data in files.items()])
    return arrivals, key, found


def add(computer, files, keep=None):
    """(how many of each outcome, what was found)"""
    arrivals, key, found = arrive(computer, files)
    said = [arrivals.add("local", key, n, keep) for n in range(len(found["pits"]))]
    arrivals.close("local", key)
    assert not list(computer.data.glob(".cryopit-copy-*")), "it left something behind"
    count = {}
    for one in said:
        count[one["result"]] = count.get(one["result"], 0) + 1
    return count, {**found, "said": [one["message"] for one in said]}


def tips(computer):
    return dict(computer.sql("SELECT site_id,current_revision_id FROM sites"))


def density(computer, site_id):
    [[raw]] = computer.sql("SELECT raw_json FROM sites WHERE site_id=?", site_id)
    folder = computer.folder_of(site_id)
    [table] = folder.glob("csv/*_density_v*")
    a = json.loads(raw)["density"][0]["a"]
    assert f",{a}" in table.read_text("utf-8"), "the CSV file and the record say the same"
    return a


def zip_of(files, name="files.zip"):
    path = folder(name)
    with zipfile.ZipFile(path, "w") as zf:
        for inside, data in files.items():
            zf.writestr(inside, data)
    return path


def unpacked(path, name=None):
    target = folder(name or path.stem)
    with zipfile.ZipFile(path) as zf:
        zf.extractall(target)
    (target / ".DS_Store").write_bytes(b"a Mac's")
    return target


def zipped_again(path):
    """Compress in Finder: the folder is in it, and a Mac's own files."""
    files = {f"{path.name}/{p.relative_to(path).as_posix()}": p.read_bytes()
             for p in sorted(path.rglob("*")) if p.is_file()}
    return zip_of({**files, f"__MACOSX/{path.name}/._cryopit.json": b"x"}, f"{path.name}.zip")


def test_what_someone_else_sent_is_known_until_it_is_changed_here():
    """Send a copy starts with this laptop's own pits."""
    ben, ana, cleo = setup("Ben", "Ana", "Cleo")
    own = ana.archive("Ridge")
    sites = [ben.archive(site) for site in ("Skyway", "County Line", "Pine Flat")]
    ben.photo(sites[0])
    add(ana, send(ben)[0])

    def received(computer=ana):
        return {p["site_id"] for p in computer.send.overview("local", **outbox(computer)) if p["received"]}
    assert received() == set(sites) and own not in received() and not received(ben)
    ana.archive("Skyway", density=300, site_id=sites[0])
    ana.sql("UPDATE site_revisions SET imported_at=datetime('now','-1 hour') WHERE imported_at IS NOT NULL")
    ana.photo(sites[1], b"\xff\xd8\xffAna's")
    assert received() == {sites[2]}
    add(cleo, send(ana)[0])
    assert received(cleo) == {own, *sites}
    # changed on two laptops, and Ana says which one counts: Ben has to hear of it
    ben.archive("Skyway", density=400, site_id=sites[0])
    assert add(ana, send(ben, sites[0])[0], keep="there")[0] == {"updated": 1}
    assert received() == {sites[2]}


def test_an_evening_with_internet_and_no_drive():
    ben, ana = setup("Ben's MacBook", "Ana's MacBook")
    sites = [ben.archive(site, date) for site, date in (
        ("Skyway", "2026-02-10"), ("County Line", "2026-02-11"), ("Pine Flat", "2026-02-12"))]
    ben.photo(sites[0])
    path, made = send(ben)
    assert made["left_out"] == [] and made["pits"] == sites and made["size"] == path.stat().st_size
    assert path.name.startswith("Ben's MacBook 3 pits 20") and path.name.endswith(".zip")
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        assert names[0] == "Read me.txt" and b"Add from file" in zf.read(names[0])
        assert names[1:] == ["WY2026_Skyway20260210_20260210.zip", "WY2026_CountyLine20260211_20260211.zip",
                             "WY2026_PineFlat20260212_20260212.zip"], names
    count, found = add(ana, path)
    assert count == {"added": 3} and not found["left_out"] and not found["deleted"], found
    assert found["pits"][0] == {"site_id": sites[0], "site": "Skyway", "date": "2026-02-10",
                                "made_on": "Ben's MacBook"}
    assert tips(ana) == tips(ben) and ana.photos(sites[0]) == {"wall.jpg": "stored"}
    assert add(ana, path)[0] == {"already": 3}
    # the next day one was corrected, one is new, and Ana had not touched them
    ben.archive("Skyway", "2026-02-10", density=300, site_id=sites[0])
    new = ben.archive("Cinder Ridge", "2026-02-13")
    path, made = send(ben, sites[0], new)
    assert add(ana, path)[0] == {"updated": 1, "added": 1}
    assert tips(ana) == tips(ben) and density(ana, sites[0]) == 300
    # one pit has the Read me beside it too: Safari unpacks what it downloads,
    # and then the pit's own ZIP is still there to choose
    path, made = send(ben, new)
    assert path.name.startswith("Ben's MacBook 1 pit 20"), made
    with zipfile.ZipFile(path) as zf:
        assert zf.namelist() == ["Read me.txt", "WY2026_CinderRidge20260213_20260213.zip"]


def test_however_it_arrives():
    """Safari unpacks what it downloads, Finder zips it again, and some download
    it twice. Whatever was chosen or dropped, the pits in it are found."""
    ben, = setup("Ben")
    one, two = ben.archive("Skyway"), ben.archive("County Line", "2026-02-11")
    ben.photo(one)
    single, sent_one, both = own(ben, one), send(ben, one)[0], send(ben)[0]
    drive = stick("KINGSTON")
    ben.keeper.choose(drive["path"]), ben.round()
    shelf, opened, all_open = ben.shelf(drive["path"]), unpacked(single), unpacked(both)
    in_two = folder("WY2026_Skyway20260210_20260210")       # Windows, "Extract all"
    shutil.copytree(opened, in_two / in_two.name)
    everything = folder("From Ben")
    shutil.copytree(all_open, everything / all_open.name)
    shutil.copytree(opened, everything / opened.name)
    (everything / "photo of us.jpg").write_bytes(JPG)
    ways = {
        "the pit's file": (single, 1), "the file with both": (both, 2), "the file with one": (sent_one, 1),
        "that unpacked": (unpacked(sent_one), 1),
        "downloaded twice": ({"WY2026_Skyway (1).zip": single.read_bytes()}, 1),
        "its folder": (opened, 1), "what is in its folder": ({
            p.relative_to(opened).as_posix(): p.read_bytes() for p in opened.rglob("*") if p.is_file()}, 1),
        "its folder in a folder": (in_two, 1), "its folder zipped again": (zipped_again(opened), 1),
        "the folder with both": (all_open, 2), "that zipped again": (zipped_again(all_open), 2),
        "the ZIPs chosen at once": ({p.name: p.read_bytes() for p in all_open.glob("*.zip")}, 2),
        "a folder with it all": (everything, 2), "that zipped": (zipped_again(everything), 2),
        "Ben's backup": (shelf, 2), "the whole backup": (shelf.parent, 2),
        "that zipped up": (zipped_again(shelf.parent), 2),
        "a file and its copy": ({"a.zip": single.read_bytes(), "b.zip": single.read_bytes()}, 1),
    }
    for way, (files, pits) in ways.items():
        [ana] = setup("Ana")
        count, found = add(ana, files)
        assert count == {"added": pits} and found["left_out"] == [], (way, count, found)
        assert tips(ana) == {s: tip for s, tip in tips(ben).items() if s == one or pits == 2}, way
        assert ana.photos(one) == {"wall.jpg": "stored"}, way
        if isinstance(files, Path):         # and as the command line gets it
            (TMP / "look").mkdir(exist_ok=True)
            search = ana.receive.look(files, TMP / "look")
            assert len(search.pits) == pits and not search.unread, way


def test_what_is_not_a_pit_says_so_and_stops_no_other():
    ben, ana = setup("Ben", "Ana")
    site_id = ben.archive("Skyway")
    ben.photo(site_id)
    good = own(ben, site_id)
    whole = good.read_bytes()
    none = "There are no pits from CryoPit in it."
    damaged = "This ZIP is damaged or not complete. Copy it again from where it was made."
    with zipfile.ZipFile(good) as zf:
        record = zf.read("cryopit.json")
    secret = zip_of({"a.txt": b"x"}, "secret.zip")
    data = bytearray(secret.read_bytes())
    for mark, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):   # as if it had a password
        data[data.index(mark) + offset] |= 1
    for files, says in (
            ({"IMG_1.jpg": JPG}, none), ({"table.csv": b"a,b"}, none), ({"empty.zip": b""}, damaged),
            ({"half.zip": whole[:len(whole) // 2]}, damaged), (zip_of({"holiday.txt": b"x"}), none),
            ({"secret.zip": bytes(data)}, "It has a password. Unpack it, then add what was in it."),
            ({"cryopit.json": record}, "This is only a part of the pit. Choose its whole folder."),
            ({"cryopit.json": b"{"}, "This ZIP was changed after CryoPit made it (its record is not whole). "
                                     "Copy it again from where it was made."),
            ({"cryopit.json": record.replace(b"cryopit-pit-v1", b"cryopit-pit-v2"), "csv/a.csv": b""},
             ana.transfer.NEWER)):
        count, found = add(ana, files)
        assert count == {} and [x["message"] for x in found["left_out"]] == [says], (files, found)
        assert found["left_out"][0]["name"], found
        # beside a good one it is said too, and the good one is added
        named = files if isinstance(files, dict) else {files.name: files.read_bytes()}
        arrivals, key, found = arrive(ana, {**{f"other/{n}": d for n, d in named.items()}, "good.zip": whole})
        assert len(found["pits"]) == 1 and arrivals.add("local", key, 0)["result"] in ("added", "already")
        assert len(found["left_out"]) == (0 if says == none and not list(named)[0].endswith(".zip") else 1)
        arrivals.close("local", key)
    assert ana.pits() == ["Skyway"]
    changed = zip_of({"cryopit.json": b"{", "csv/a.csv": b""}, "from Ben.zip")
    assert add(ana, changed)[1]["left_out"][0]["name"] == "from Ben.zip", "named as the file that was chosen"


def test_half_of_an_unpacked_pit_changes_nothing():
    ben, ana = setup("Ben", "Ana")
    site_id = ben.archive("Skyway")
    ben.photo(site_id)
    add(ana, send(ben)[0])
    before = tips(ana)
    ben.archive("Skyway", density=300, site_id=site_id)
    for lost in ("csv/*density*", "uploads/*/*.jpg", "figures/*"):
        opened = unpacked(own(ben, site_id))
        next(opened.glob(lost)).unlink()
        count, found = add(ana, opened)
        assert count == {"left": 1} and "a file is missing or was added" in found["said"][0], (lost, found)
        assert tips(ana) == before and density(ana, site_id) == 250
    # one that a program changed, or that someone added, too
    opened = unpacked(own(ben, site_id))
    table = next(opened.glob("csv/*density*"))
    table.write_bytes(table.read_bytes() + b"\n")
    count, found = add(ana, opened)
    assert count == {"left": 1} and "checksum of csv/" in found["said"][0], found
    opened = unpacked(own(ben, site_id))
    (opened / "figures" / "my own.png").write_bytes(b"x")
    assert add(ana, opened)[0] == {"updated": 1}, "a file beside those of the pit stays out"
    assert not list(ana.folder_of(site_id).rglob("my own.png"))


def test_nothing_that_arrives_gets_out_of_its_folder():
    ben, ana = setup("Ben", "Ana")
    opened = unpacked(own(ben, ben.archive("Skyway")))
    record = json.loads((opened / "cryopit.json").read_text("utf-8"))
    victim = record["files"][0]
    outside = TMP / "outside.csv"
    shutil.copyfile(opened / victim["path"], outside)
    files = {p.relative_to(opened).as_posix(): p.read_bytes() for p in opened.rglob("*")
             if p.is_file() and p.name != "cryopit.json" and p.name != ".DS_Store"}
    data = files.pop(victim["path"])

    def everything():
        return sorted(str(p) for p in TMP.rglob("*") if ana.data not in p.parents)
    before = everything()
    for name in (str(outside), os.path.relpath(outside, opened), "../../outside.csv", "C:/outside.csv",
                 "csv/C:x.csv", "csv/../../outside.csv", "csv\\..\\outside.csv", "outside.csv", "csv/.hidden",
                 "csv/a\x00b", "csv/a.csv ", "csv//a.csv", "exports/a.csv", "csv/con|x"):
        for named in ({name: data}, {}):    # with the file in it, or only pointing to one
            changed = {**record, "files": [{**victim, "path": name}, *record["files"][1:]]}
            inside = {"cryopit.json": json.dumps(changed).encode(), **files, **named}
            for arrival in (inside, {f"Pit/{n}": d for n, d in inside.items()}, zip_of(inside)):
                count, found = add(ana, arrival)
                assert set(count) <= {"left"} and (count or found["left_out"]), (name, count, found)
    # as links, and one name for two files
    evil = folder("links.zip")
    with zipfile.ZipFile(evil, "w") as zf:
        for name, content in {"cryopit.json": json.dumps(record).encode(), **files}.items():
            zf.writestr(name, content)
        link = zipfile.ZipInfo(victim["path"])
        link.external_attr = 0o120777 << 16
        zf.writestr(link, str(outside))
    assert add(ana, evil)[0] == {"left": 1}
    assert ana.pits() == [] and not list((ana.data / "exports").glob("[!.]*"))
    assert [p for p in everything() if "mail-" not in p] == [p for p in before if "mail-" not in p]


def test_a_file_that_would_fill_the_disk():
    ben, ana = setup("Ben", "Ana")
    ben.archive("Skyway"), ben.archive("County Line")
    path, _ = send(ben)
    usage = shutil.disk_usage(TMP)
    full = "The disk with your pits is full. Make room, then try again."
    with patch.object(ana.receive.shutil, "disk_usage", lambda _: usage._replace(free=1000)):
        arrivals = ana.receive.Arrivals(**outbox(ana))
        key = arrivals.open("local")
        try:
            arrivals.take("local", key, 0, io.BytesIO(b"x" * 100))
        except ana.transfer.TransferError as exc:
            assert str(exc) == full
        else:
            raise AssertionError("it was written")
        arrivals.close("local", key)
    arrivals, key, found = arrive(ana, path)
    with patch.object(ana.receive.shutil, "disk_usage", lambda _: usage._replace(free=1000)):
        assert arrivals.add("local", key, 0) == {"result": "left", "message": full}
        (TMP / "look").mkdir(exist_ok=True)
        search = ana.receive.Search(TMP / "look")
        search.zip(path, "x.zip")
        assert [x["message"] for x in search.unread] == [full]
    assert arrivals.add("local", key, 0)["result"] == "added", "once there is room it goes on"
    assert arrivals.add("local", key, 0)["result"] == "added", "asked again, for the answer got lost"
    arrivals.close("local", key)
    # ZIPs in ZIPs without an end, and one that says it is enormous
    deep = path
    for _ in range(5):
        deep = zip_of({"a.zip": deep.read_bytes(), "b.txt": b"x"})
    count, found = add(ana, deep)
    assert count == {} and len(found["left_out"]) == 1, found
    with patch.object(ana.transfer, "MAX_UNCOMPRESSED", 100):
        count, found = add(ana, path)
        assert count == {} and "more in it than CryoPit can take" in found["left_out"][0]["message"], found


def test_an_arrival_is_its_accounts_own_and_does_not_stay():
    ben, ana = setup("Ben", "Ana")
    ben.archive("Skyway")
    path, _ = send(ben)
    arrivals = ana.receive.Arrivals(**outbox(ana))
    mine = arrivals.open("ana")
    arrivals.take("ana", mine, 0, io.BytesIO(path.read_bytes()))
    size = path.stat().st_size
    for call in (lambda: arrivals.take("eve", mine, 0, io.BytesIO(b"x")), lambda: arrivals.add("eve", mine, 0),
                 lambda: arrivals.look("eve", mine, [["a.zip", size]]), lambda: arrivals.close("eve", mine),
                 lambda: arrivals.take("ana", "nope", 0, io.BytesIO(b"x")),
                 lambda: arrivals.take("ana", mine, size + 1, io.BytesIO(b"x")),    # a piece is missing
                 lambda: arrivals.look("ana", mine, [["a.zip", size - 1]]),
                 lambda: arrivals.look("ana", mine, [["a.zip", -1]]), lambda: arrivals.look("ana", mine, [[5, size]]),
                 lambda: arrivals.add("ana", mine, 0), lambda: arrivals.add("ana", mine, -1)):
        try:
            call()
        except ana.transfer.TransferError as exc:
            assert "hoose it again" in str(exc) or "could not read what was chosen" in str(exc), exc
        else:
            raise AssertionError("let through")
    assert len(arrivals.look("ana", mine, [["a.zip", size]])["pits"]) == 1
    assert arrivals.add("ana", mine, 0)["result"] == "added"
    assert ana.sql("SELECT owner FROM sites") == [("ana",)]
    # a window that was closed: gone when the next one comes an hour later
    with patch.object(ana.receive.time, "monotonic", lambda real=ana.receive.time.monotonic: real() + 3700):
        other = arrivals.open("ana")
        assert len(list(ana.data.glob(".cryopit-copy-*"))) == 1
        arrivals.close("ana", other)
    assert not list(ana.data.glob(".cryopit-copy-*"))


def test_the_outbox_makes_a_file_a_pit_at_a_time():
    ben, = setup("Ben")
    sites = [ben.archive(f"Pit {n}", f"2026-02-1{n}") for n in range(3)]
    ben.photo(sites[1])
    how, boxes = {**outbox(ben), "made_on": "Ben"}, ben.send.Outbox()
    [first, second, third] = ben.send.overview("local", **outbox(ben))
    assert [p["photos"] for p in (first, second, third)] == [0, 1, 0] and second["photo_bytes"] == 8
    assert first["bytes"] == sum(p.stat().st_size for part in ("csv", "figures")
                                 for p in (ben.folder_of(sites[0]) / part).iterdir())
    made = boxes.open("local", sites, **how)
    assert made["of"] == 3
    for n in (0, 0, 1, 2, 1):       # a browser that got no answer asks again
        boxes.add("local", made["id"], n)
    told = boxes.finish("local", made["id"])
    path, name = boxes.find("local", made["id"])
    assert name == told["name"] and path.stat().st_size == told["size"]
    assert " 3 pits " in name and len(told["pits"]) == 3 and len(zipfile.ZipFile(path).namelist()) == 4, name
    assert boxes.find("local", made["id"])[0] == path, "Safari asks a second time to share it"
    for call in (lambda: boxes.find("eve", made["id"]), lambda: boxes.add("eve", made["id"], 0),
                 lambda: boxes.finish("eve", made["id"]), lambda: boxes.add("local", made["id"], 0),
                 lambda: boxes.drop("eve", made["id"]), lambda: boxes.sent("eve", made["id"]),
                 lambda: boxes.find("local", "nope"),
                 lambda: boxes.open("local", [], **how)):
        try:
            call()
        except ben.transfer.TransferError:
            continue
        raise AssertionError("let through")
    boxes.drop("local", made["id"])
    assert not path.exists() and ben.sql("SELECT * FROM sent_pits") == []


def test_what_has_gone_is_known_until_it_changes():
    """The next time only the rest is ticked. CryoPit notes it, not the browser."""
    [ben] = setup("Ben")
    sites = [ben.archive(f"Pit {n}", f"2026-02-1{n}") for n in range(4)]
    ben.photo(sites[1])
    boxes = ben.send.Outbox()

    def goes(*which, photos=True, on_its_way=True):
        made = boxes.open("local", [sites[n] for n in which], photos=photos, **outbox(ben))
        for n in range(made["of"]):
            boxes.add("local", made["id"], n)
        if on_its_way == "too early":
            boxes.sent("local", made["id"])
        boxes.finish("local", made["id"])
        if on_its_way is True:
            boxes.sent("local", made["id"])
        return made["id"]

    def says():
        pits = {p["site_id"]: p for p in ben.send.overview("local", **outbox(ben))}
        return ["all" if pits[s]["whole"] else "no photos" if pits[s]["sent"] else "" for s in sites]
    assert says() == ["", "", "", ""]
    goes(0, 1, on_its_way=False), goes(0, 1, on_its_way="too early")
    assert says() == ["", "", "", ""], "a file that was made is not yet one that went"
    goes(0, 1, photos=False)
    assert says() == ["all", "no photos", "", ""], "of a pit without photographs, all has gone"
    goes(1)
    assert says() == ["all", "all", "", ""]
    # Without photographs this time: they went before. The day is the one all of it went.
    ben.sql("UPDATE sent_pits SET sent_at='2026-02-12 23:30:00'")
    goes(0, 1, photos=False)
    days = {p["site_id"]: p["sent"] for p in ben.send.overview("local", **outbox(ben))}
    assert says() == ["all", "all", "", ""] and days[sites[1]] == "2026-02-12T23:30:00Z" != days[sites[0]]
    # what changes it, and what does not
    goes(2)
    ben.archive("Pit 1", "2026-02-11", site_id=sites[1])
    assert says() == ["all", "all", "all", ""], "archived again as it was"
    ben.archive("Pit 0", "2026-02-10", density=300, site_id=sites[0]), ben.photo(sites[2])
    assert says() == ["", "all", "no photos", ""]
    # changed while its file waited to be shared
    waits = goes(3, on_its_way=False)
    ben.archive("Pit 3", "2026-02-13", density=300, site_id=sites[3])
    boxes.sent("local", waits)
    assert says()[3] == ""
    # one that could not go, and one that was deleted meanwhile
    shutil.rmtree(ben.folder_of(sites[3]) / "csv")
    goes(0, 3), ben.trash.move_to_trash(sites[0]), goes(1)
    waits = goes(2, on_its_way=False)
    ben.trash.move_to_trash(sites[2]), boxes.sent("local", waits)
    ben.trash.restore(sites[0]), ben.trash.restore(sites[2])
    assert says() == ["all", "all", "no photos", ""], "Recently Deleted kept what was noted"


def test_everyones_pits_in_one_list():
    """From a server where people sign in to a computer where nobody does."""
    ben, cleo, server, lab = setup("Ben", "Cleo", "Server", "Lab")
    ben.photo(ben.archive("Skyway")), ben.archive("Ridge", pid="GM1")
    cleo.archive("County"), cleo.archive("Pine", "2026-02-12", pid="GM1")

    def command(*words):
        with contextlib.redirect_stdout(io.StringIO()):
            return server.transfer.main(["--data-dir", str(server.data), *map(str, words)])
    for laptop, name in ((ben, "ben.li"), (cleo, "cleo.park")):
        assert command("import", send(laptop)[0], "--owner", name) == 0
    sites = {owner: {p["site_id"] for p in server.send.overview(owner, **outbox(server))}
             for owner in ("ben.li", "cleo.park", "local", "eve", "", None)}
    assert [len(s) for s in sites.values()] == [2, 2, 0, 0, 0, 0], "in the browser nobody gets another's"
    bens, all_of_them = folder("ben.zip"), folder("everyone.zip")
    assert command("export", "--owner", "ben.li", "--output", bens) == 0
    assert add(lab, bens)[0] == {"added": 2} and lab.pits() == ["Ridge", "Skyway"]
    assert command("export", "--everyone", "--output", all_of_them) == 0
    counts, found = add(lab, all_of_them)
    assert counts == {"already": 2, "added": 1, "left": 1} and lab.pits() == ["County", "Ridge", "Skyway"], counts
    assert any("Pit ID GM1 is already used here" in why for why in found["said"]), found
    assert [p["photos"] for p in lab.send.overview("local", **outbox(lab))].count(1) == 1, "its photograph came along"
    # what is not finished stays out, and both at once make no sense
    server.sql("UPDATE sites SET pending_export_folder=export_folder")
    with contextlib.redirect_stderr(io.StringIO()) as err:
        assert command("export", "--everyone", "--output", folder("none.zip")) == 2
        try:
            command("export", "--everyone", "--owner", "ben.li", "--output", folder("both.zip"))
        except SystemExit as stop:
            assert stop.code == 2
        else:
            raise AssertionError("let through")
    assert "There are no archived pits here." in err.getvalue(), err.getvalue()


def test_nobody_sends_a_pit_that_is_not_theirs():
    """Also not one from before people signed in, to someone who knows its ID."""
    [server] = setup("Server")
    before = server.archive("Skyway")
    for owner in ("eve", "", None):
        try:
            server.send.write(folder("eve.zip"), [before], owner=owner, **outbox(server))
        except server.transfer.TransferError as exc:
            assert "Skyway" not in str(exc), exc
        else:
            raise AssertionError(f"{owner!r} got it")
    for owner in ("local", server.send.EVERYONE):
        assert server.send.write(folder("all.zip"), [before], owner=owner, **outbox(server))["pits"] == [before]


def test_a_pit_that_cannot_be_sent_says_why_and_stops_no_other():
    ben, ana = setup("Ben", "Ana")
    good, broken, lost = ben.archive("Good"), ben.archive("Broken"), ben.archive("Lost photo")
    shutil.rmtree(ben.folder_of(broken) / "csv")
    ben.photo(lost).unlink()
    path, made = send(ben)
    assert set(made["pits"]) == {good, lost}
    assert [(x["site"], x["message"]) for x in made["left_out"]] == [
        ("Broken", "Broken20260210 is missing its CSV files or figures. Open the pit and archive it again.")]
    count, _ = add(ana, path)
    assert count == {"added": 2} and ana.pits() == ["Good", "Lost photo"]
    for sites, says in (([broken], "Broken20260210 is missing"), (["gone"], "This pit is not here any more."),
                        ([broken, "gone"], "None of these 2 pits could be copied. The first: ")):
        try:
            send(ben, *sites)
        except ben.transfer.TransferError as exc:
            assert str(exc).startswith(says), exc
        else:
            raise AssertionError(sites)


def test_a_pit_that_could_not_be_put_in_leaves_a_whole_file():
    ben, ana = setup("Ben", "Ana")
    for n in range(2):
        ben.archive(f"Pit {n}", f"2026-02-1{n}")
    whole, tries = zipfile.ZipFile.write, []

    def held(zf, path, name, *how):         # a virus scanner had the first one just then
        tries.append(name)
        if len([t for t in tries if t.startswith("WY")]) == 1:
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(path))
        whole(zf, path, name, *how)
    with patch.object(zipfile.ZipFile, "write", lambda zf, path, name, *how: (
            held if name.startswith("WY") else whole)(zf, path, name, *how)):
        path, made = send(ben)
    assert len(made["pits"]) == len(made["left_out"]) == 1, made
    assert len(zipfile.ZipFile(path).namelist()) == 2, "its Read me is in it once"
    assert add(ana, path)[0] == {"added": 1}


def test_a_file_that_is_held_for_a_moment_keeps_the_pits_in_it():
    ben, ana = setup("Ben", "Ana")
    for n in range(3):
        ben.archive(f"Pit {n}", f"2026-02-1{n}")
    parcel = ben.send.Parcel(ben.data / "x.zip")
    parcel.add(0)
    really, held = open, []

    def once(path, mode="r", *how, **more):     # Windows, while a virus scanner reads it
        # that file only: there, CryoPit opens others this way too, to have them on the disk
        if mode == "r+b" and str(path) == str(parcel.output) and not held:
            held.append(path)
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(path))
        return really(path, mode, *how, **more)
    with patch("builtins.open", once), patch("io.open", once):
        parcel.add(1)
    parcel.add(2)
    made = parcel.finish()
    assert held and len(made["pits"]) == 2, made
    assert [pit["message"][:23] for pit in made["left_out"]] == ["CryoPit could not write"], made
    assert add(ana, parcel.output)[0] == {"added": 2}


def test_a_disk_that_fills_up_while_the_file_is_made():
    ben, = setup("Ben")
    for n in range(3):
        ben.archive(f"Pit {n}", f"2026-02-1{n}")
    usage, whole = shutil.disk_usage(TMP), zipfile.ZipFile.write

    def full(zf, path, name, *how):         # another program took the rest just then
        zf.writestr(name, Path(path).read_bytes()[:100])
        zf.close = lambda: zf.fp.close()    # no room for its list of contents either
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
    second = [whole, full, whole]
    for what in (patch.object(ben.send.shutil, "disk_usage", lambda _: usage._replace(free=1000)),
                 patch.object(zipfile.ZipFile, "write", lambda zf, path, name, *how: (
                     second.pop(0) if name.startswith("WY") else whole)(zf, path, name, *how))):
        with what:
            try:
                send(ben)
            except ben.transfer.TransferError as exc:
                assert str(exc) == "The disk with your pits is full. Make room, then try again.", exc
            else:
                raise AssertionError("a file that is not whole")


def test_without_photographs_and_later_with_them():
    ben, ana = setup("Ben", "Ana")
    site_id = ben.archive("Skyway")
    ben.photo(site_id, JPG + os.urandom(200_000))
    small, made = send(ben, photos=False)
    assert made["size"] < 100_000
    arrivals, key, found = arrive(ana, small)
    said = arrivals.add("local", key, 0)
    arrivals.close("local", key)
    assert (said["result"], said["photos_left_out"]) == ("added", 1), said
    assert ana.photos(site_id) == {} and ana.sql("SELECT * FROM attachment_uploads") == []
    ana.archive("Skyway", density=270, site_id=site_id)     # and Ana goes on with it meanwhile
    assert add(ana, send(ben)[0])[0] == {"updated": 1}
    assert ana.photos(site_id) == {"wall.jpg": "stored"} and density(ana, site_id) == 270
    assert add(ana, small)[0] == {"already": 1} and ana.photos(site_id) == {"wall.jpg": "stored"}


def both_changed(*names):
    """The computers, each with the pit, and the first two changed it."""
    all_ = setup(*names)
    site_id = all_[0].archive("Skyway")
    for other in all_[1:]:
        add(other, send(all_[0])[0])
    all_[0].archive("Skyway", density=300, site_id=site_id)
    all_[0].photo(site_id, JPG + b"0", "of 0.jpg")
    all_[1].archive("Skyway", density=400, site_id=site_id)
    all_[1].photo(site_id, JPG + b"1", "of 1.jpg")
    return site_id, *all_


def whole(computer, site_id):
    """Its versions are one line, and its own backup takes it."""
    computer.transfer.create_transfer(TMP / "check.zip", site_id, owner="local", **outbox(computer))
    assert not computer.sql("PRAGMA foreign_key_check")
    return computer.sql("SELECT COUNT(*) FROM site_revisions WHERE site_id=?", site_id)[0][0]


def test_keep_this_one():
    for keep, stays in (("here", 400), ("there", 300)):
        site_id, ana, ben, cleo = both_changed("Ana", "Ben", "Cleo")
        path, _ = send(ana)
        count, found = add(ben, path)
        assert count == {"both": 1} and found["said"] == ["Changed here and in the copy."], found
        assert density(ben, site_id) == 400, "nothing happens before someone chose"
        assert add(ben, path, keep)[0] == {"updated": 1}
        assert density(ben, site_id) == stays
        assert ben.photos(site_id) == {"of 0.jpg": "stored", "of 1.jpg": "stored"}, "of both"
        assert whole(ben, site_id) == 4, "and what was not chosen stays in its history"
        assert add(ben, path)[0] == {"already": 1}, "it is not asked again"
        # Ana gets it back and has nothing to choose, and Cleo neither
        assert add(ana, send(ben)[0])[0] == {"updated": 1}
        assert density(ana, site_id) == stays and tips(ana) == tips(ben)
        assert ana.photos(site_id) == ben.photos(site_id) and whole(ana, site_id) == 4
        assert add(cleo, send(ana)[0])[0] == {"updated": 1} and tips(cleo) == tips(ana)
        # and it goes on from there
        cleo.archive("Skyway", density=500, site_id=site_id)
        for other in (ana, ben):
            assert add(other, send(cleo)[0])[0] == {"updated": 1} and density(other, site_id) == 500
            assert whole(other, site_id) == 5


def test_both_choose_at_once():
    for ana_keeps, ben_keeps, agree in (("here", "there", True), ("there", "here", True),
                                        ("here", "here", False), ("there", "there", False)):
        site_id, ana, ben, cleo = both_changed("Ana", "Ben", "Cleo")
        of_ana, of_ben = send(ana)[0], send(ben)[0]
        assert add(ana, of_ben, ana_keeps)[0] == add(ben, of_ana, ben_keeps)[0] == {"updated": 1}
        assert (tips(ana) == tips(ben)) == agree
        if not agree:
            assert add(ana, send(ben)[0])[0] == {"both": 1}, "asked once more"
            assert add(ana, send(ben)[0], "here")[0] == {"updated": 1}
            assert add(ben, send(ana)[0])[0] == {"updated": 1}
        else:       # the versions are in another order on each, and that is no difference
            assert add(ana, send(ben)[0])[0] == {"already": 1} == add(ben, send(ana)[0])[0]
        assert density(ana, site_id) == density(ben, site_id) and tips(ana) == tips(ben)
        ana.archive("Skyway", density=600, site_id=site_id)
        assert add(ben, send(ana)[0])[0] == {"updated": 1} and density(ben, site_id) == 600
        assert whole(ana, site_id) == whole(ben, site_id)
        assert add(cleo, send(ben)[0])[0] == {"updated": 1} and whole(cleo, site_id) == whole(ben, site_id)


def test_the_same_change_on_both_is_no_question():
    ana, ben = setup("Ana", "Ben")
    site_id = ana.archive("Skyway")
    add(ben, send(ana)[0])
    for computer in (ana, ben):
        computer.archive("Skyway", density=300, site_id=site_id)
    ana.photo(site_id)
    assert add(ben, send(ana)[0])[0] == {"updated": 1} and ben.photos(site_id) == {"wall.jpg": "stored"}
    assert add(ana, send(ben)[0])[0] == {"updated": 1} and tips(ana) == tips(ben)


def test_the_one_that_is_kept_has_another_pit_id():
    """Its folder is called after the version that counts; and when that name is
    taken here, it says so and nothing changes."""
    for keep in ("here", "there"):
        ana, ben = setup("Ana", "Ben")
        site_id = ana.archive("Skyway", pid="PIT1")
        ana.photo(site_id)
        add(ben, send(ana)[0])
        ana.archive("Skyway", pid="PIT1a", site_id=site_id), ben.archive("Skyway", pid="PIT1b", site_id=site_id)
        assert add(ben, send(ana)[0], keep)[0] == {"updated": 1}
        name = "PIT1b" if keep == "here" else "PIT1a"
        assert ben.folder_of(site_id).name == f"WY2026_{name}_20260210" and ben.photos(site_id)
        assert [p.name for p in (ben.data / "exports").iterdir() if not p.name.startswith(".")] == [
            f"WY2026_{name}_20260210"] and whole(ben, site_id) == 4
    ana, ben = setup("Ana", "Ben")
    site_id = ana.archive("Skyway", pid="PIT 1")
    add(ben, send(ana)[0])
    ana.archive("Skyway", pid="PIT 2", site_id=site_id), ben.archive("Skyway", density=300, pid="PIT 1", site_id=site_id)
    ben.archive("County Line", pid="PIT_2")         # its folder has the same name
    before = tips(ben)
    count, found = add(ben, send(ana)[0], "there")
    assert count == {"left": 1} and "same name as that of pit PIT_2" in found["said"][0], found
    assert tips(ben) == before and not ben.sql("SELECT 1 FROM sites WHERE pending_export_folder IS NOT NULL")
    assert add(ben, send(ana)[0], "here")[0] == {"updated": 1} and whole(ben, site_id) == 4


def test_the_backup_agrees_with_what_was_chosen():
    """Email and the backup have the same files, so they can be mixed."""
    site_id, ana, ben = both_changed("Ana", "Ben")
    drive = stick("KINGSTON")
    for one in (ana, ben, ana):
        one.keeper.choose(drive["path"]), one.round()
    [source] = ana.keeper.status()["sources"]
    assert [b["message"] for b in source["blocked"]] == ["Changed here and in the copy."], source
    add(ana, send(ben)[0], "there")
    ana.keeper.changed()
    status = ana.round()
    assert status["state"] == "done" and len(zips(ana.shelf(drive["path"]))) == 1, status
    assert [(s["changed"], s["blocked"]) for s in status["sources"]] == [(0, [])]
    assert offers(ben.round()) == {"Ana": 1} and add_all(ben, "Ana")["updated"] == 1
    assert tips(ana) == tips(ben) and ben.round()["state"] == "done"
    assert ana.shelf(drive["path"]).name == "Ana" and ben.shelf(drive["path"]).name == "Ben"
    assert offers(ana.round()) == {"Ben": 0}


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]

if __name__ == "__main__":
    import traceback
    failed, wanted = 0, sys.argv[1:]
    try:
        for test in TESTS:
            if wanted and not any(w in test.__name__ for w in wanted):
                continue
            try:
                with contextlib.redirect_stderr(io.StringIO()) as log:
                    test()
                print("PASS", test.__name__)
            except Exception:
                failed += 1
                print("FAIL", test.__name__, log.getvalue()[-2000:])
                traceback.print_exc()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print(f"{len(TESTS) - failed} passed, {failed} failed")
    raise SystemExit(1 if failed else 0)
