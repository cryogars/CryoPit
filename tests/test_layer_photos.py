"""A layer's photographs stay with it when its depth is corrected
(cryopit/layer_photos.py): in the pit, and between two computers.

Run:  python3 tests/test_layer_photos.py
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_backup_folder import STILL_THERE, add_all, offers, setup, stick     # noqa: E402
from test_send_receive import add, own                           # noqa: E402

A, B, C = (62, 45), (45, 30.5), (30.5, 0)       # three layers, from the surface down


def jpg(name):
    return b"\xff\xd8\xff" + name.encode()


def sha(name):
    return hashlib.sha256(jpg(name)).hexdigest()


def archive(computer, layers, site_id=None, *, was=None, since="now", waiting=(), site="Ridge", note="",
            moves=None, ok=True):
    """Archive a pit with these layers. ``was``: where the form has the photographs
    of each, in the same order; ``since``: the version it was opened from."""
    payload = {
        "meta": {"pit_id": f"{site}20260210", "campaign": "WY2026", "date": "2026-02-10",
                 "location": "Grand Mesa", "site": site, "total_depth": 100, "recorded_by": "A",
                 "surveyors": "B", "density_resolution_method": "interval_precedence", "comments": note},
        "weather": {}, "ground": {}, "temperature": [], "density": [], "lwc": [], "ssa": [],
        "stratigraphy": [{"top": top, "bottom": bottom, "gtype": "", "hardness": "", "wetness": ""}
                         for top, bottom in layers],
        "ssa_calibration": {}, "instruments": [], "attachment_manifest": list(waiting)}
    if was:
        payload["photo_moves"] = {
            "since": tip(computer, site_id) if since == "now" else since,
            "layers": [[*a, *b] for a, b in zip(was, layers) if a and a != b]}
    if moves is not None:
        payload["photo_moves"] = moves
    result = computer.archive_lifecycle.archive_payload(
        payload, site_id, lambda _: (b"\x89PNG\r\n\x1a\nPNG", b"%PDF-1.4\nPDF"))
    assert result["ok"] is ok, result
    computer.keeper.changed()
    return result["site_id"] if ok else result["msg"]


def tip(computer, site_id):
    return computer.sql("SELECT current_revision_id FROM sites WHERE site_id=?", site_id)[0][0]


def photo(computer, site_id, layer, name, filename=None):
    """A photograph stored under a layer."""
    filename = filename or f"{name}.jpg"
    path = computer.folder_of(site_id) / computer.attachment_storage.target_relpath(
        "stratigraphy", *layer, filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(jpg(name))
    computer.sql("INSERT INTO attachments(site_id,category,filename,sha256,top_cm,bottom_cm,storage_status,"
                 "pending_delete) VALUES (?,'stratigraphy',?,?,?,?,'stored',0)", site_id, filename, sha(name), *layer)
    [[number]] = computer.sql("SELECT MAX(attachment_id) FROM attachments")
    computer.sql("INSERT INTO attachment_uploads(queue_id,site_id,category,original_filename,status,attachment_id,"
                 "server_sha256,top_cm,bottom_cm) VALUES (?,?,'stratigraphy',?,'stored',?,?,?,?)",
                 str(uuid.uuid4()), site_id, filename, number, sha(name), *layer)
    computer.keeper.changed()
    return path


def filed(computer, site_id):
    """{(top, bottom): the photographs of that layer}, read from the files."""
    folder, out = computer.folder_of(site_id), {}
    rows = computer.sql("SELECT top_cm,bottom_cm,filename,sha256,storage_status FROM attachments "
                        "WHERE site_id=? AND category='stratigraphy'", site_id)
    paths = set()
    for top, bottom, filename, digest, status in rows:
        path = folder / computer.attachment_storage.target_relpath("stratigraphy", top, bottom, filename)
        assert (status == "stored") == path.is_file(), (path, status)
        if status == "stored":
            assert path not in paths, f"two photographs have one file, {path}"
            paths.add(path)
            assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, f"another photograph is in {path}"
            out.setdefault((top, bottom), []).append(path.read_bytes()[3:].decode())
    there = {p for p in (folder / "uploads").rglob("*") if p.is_file()}
    assert there == paths, f"left behind: {there - paths}"
    assert all(any(p.iterdir()) for p in folder.glob("uploads/stratigraphy/*")), "an empty folder"
    for top, bottom, a_top, a_bottom in computer.sql(
            "SELECT u.top_cm,u.bottom_cm,a.top_cm,a.bottom_cm FROM attachment_uploads u JOIN attachments a "
            "USING (attachment_id) WHERE u.site_id=?", site_id):
        assert (top, bottom) == (a_top, a_bottom), "its upload says another layer"
    return {layer: sorted(names) for layer, names in out.items()}


def expect(computer, site_id, layer, name):
    """What the browser's manifest says of a photograph that waits there."""
    return {"queue_id": str(uuid.uuid5(uuid.NAMESPACE_URL, name)), "category": "stratigraphy", "filename": f"{name}.jpg",
            "mime_type": "image/jpeg", "size_bytes": 3 + len(name), "sha256": sha(name),
            "top_cm": layer[0], "bottom_cm": layer[1]}


# ---- in the pit

def test_a_corrected_layer_keeps_its_photos():
    [mac] = setup("Mac")
    pit = archive(mac, [A, B, C])
    photo(mac, pit, A, "a1"), photo(mac, pit, A, "a2"), photo(mac, pit, B, "b1")
    was_there = mac.folder_of(pit) / "uploads/stratigraphy/062-045cm"
    (was_there / ".DS_Store").write_bytes(b"a Mac's")
    archive(mac, [(62, 40), (40, 30.5), C], pit, was=[A, B, C])
    assert filed(mac, pit) == {(62, 40): ["a1", "a2"], (40, 30.5): ["b1"]}
    assert not was_there.exists()
    # and once more, with the pit's own folder getting another name
    mac.sql("UPDATE sites SET pit_id='Other20260210' WHERE site_id=?", pit)
    archive(mac, [(62, 41.5), (41.5, 30.5), C], pit, was=[(62, 40), (40, 30.5), C], site="Other")
    assert filed(mac, pit) == {(62, 41.5): ["a1", "a2"], (41.5, 30.5): ["b1"]}
    assert mac.folder_of(pit).name == "WY2026_Other20260210_20260210"
    mac.transfer.verify_transfer(own(mac, pit))


def test_two_layers_can_change_places_and_all_can_shift():
    [mac] = setup("Mac")
    pit = archive(mac, [A, B, C])
    # the same name in two folders, as after a merge of two computers' photographs
    for layer, name in ((A, "a"), (B, "b"), (C, "c")):
        photo(mac, pit, layer, name, "Ridge_stratigraphy_01.jpg")
    photo(mac, pit, A, "both"), photo(mac, pit, B, "both", "both again.jpg")      # it shows two layers
    archive(mac, [B, A, C], pit, was=[A, B, C])
    assert filed(mac, pit) == {B: ["a", "both"], A: ["b", "both"], C: ["c"]}
    # a layer was forgotten at the top: each is one further down
    top = (80, 62)
    archive(mac, [top, A, B, C], pit, was=[None, B, A, C], note="x")
    assert filed(mac, pit) == {A: ["a", "both"], B: ["b", "both"], C: ["c"]}
    archive(mac, [top, A, B, C, (10, 0)], pit, was=[A, B, C, None, None], note="y")
    assert filed(mac, pit) == {top: ["a", "both"], A: ["b", "both"], B: ["c"]}


def test_the_same_archive_twice_moves_once():
    """The answer was lost, and the form sends the same again."""
    [mac] = setup("Mac")
    pit = archive(mac, [A, B, C])
    photo(mac, pit, A, "a"), photo(mac, pit, B, "b")
    opened = tip(mac, pit)
    archive(mac, [B, A, C], pit, was=[A, B, C], since=opened)
    archive(mac, [B, A, C], pit, was=[A, B, C], since=opened)
    assert filed(mac, pit) == {B: ["a"], A: ["b"]}
    archive(mac, [B, A, C], pit, was=[A, B, C], since=opened, note="and a word more")
    assert filed(mac, pit) == {B: ["a"], A: ["b"]}
    # a phone added a word meanwhile, and no depth changed: the form is still right
    opened = tip(mac, pit)
    archive(mac, [B, A, C], pit, note="from the phone")
    archive(mac, [(45, 33), (62, 45), (33, 0)], pit, was=[B, A, C], since=opened)
    assert filed(mac, pit) == {(45, 33): ["a"], A: ["b"]}
    archive(mac, [A, B], pit, was=[(45, 33), A], since=str(uuid.uuid4()), note="of a version nobody knows")
    assert filed(mac, pit) == {(45, 33): ["a"], A: ["b"]}


def test_what_does_not_fit_is_left_out_and_never_stops_the_pit():
    [mac] = setup("Mac")
    pit = archive(mac, [A, B, C])
    photo(mac, pit, A, "a")
    for n, said in enumerate(([[*A, 62, 41]], [[62, 45, "62", 40]], [[62, 45, 62]], [[None, 45, 62, 40]],
                              [[62, 45, True, 0]], [7], 7, None, {}, [[62, 45, 1e999, 0]])):
        archive(mac, [A, B, C], pit, moves={"since": tip(mac, pit), "layers": said}, note=str(n))
    for n, said in enumerate(([1], 7, "x", {}, {"layers": [[*A, *B]]}, {"since": [1], "layers": [[*A, *B]]})):
        archive(mac, [A, B, C], pit, moves=said, note=f"again {n}")
    assert filed(mac, pit) == {A: ["a"]}
    archive(mac, [(62, 40), B, C], pit, was=[A, B, C])
    assert filed(mac, pit) == {(62, 40): ["a"]}
    assert "photo_moves" not in mac.sql("SELECT raw_json FROM sites")[0][0], "it is no part of the record"


def test_a_layer_holds_twenty():
    [mac] = setup("Mac")
    pit = archive(mac, [A, B])
    for n in range(12):
        photo(mac, pit, A, f"a{n}"), photo(mac, pit, (50, 40), f"o{n}")     # its layer is gone
    archive(mac, [(50, 40), B], pit, was=[A, B], waiting=[expect(mac, None, A, "w")])
    assert len(filed(mac, pit)[(50, 40)]) == 20 and len(filed(mac, pit)[A]) == 4, "the rest is still in Attachments"
    mac.transfer.verify_transfer(own(mac, pit))
    # two full layers change places
    [full] = setup("Full")
    pit = archive(full, [A, B])
    for n in range(20):
        photo(full, pit, A, f"a{n}"), photo(full, pit, B, f"b{n}")
    archive(full, [B, A], pit, was=[A, B])
    assert [(layer, names[0][0], len(names)) for layer, names in sorted(filed(full, pit).items())] == [(B, "a", 20), (A, "b", 20)]
    # the same photograph is under that layer already: it stays where it is
    [other] = setup("Other")
    pit = archive(other, [A, B])
    photo(other, pit, A, "x"), photo(other, pit, A, "a"), photo(other, pit, (62, 40), "x", "again.jpg")
    archive(other, [(62, 40), B], pit, was=[A, B])
    assert filed(other, pit) == {(62, 40): ["a", "x"], A: ["x"]}


def test_a_crash_between_the_record_and_the_files_loses_nothing():
    [mac] = setup("Mac")
    pit = archive(mac, [A, B, C])
    for layer, name in ((A, "a"), (B, "b"), (C, "c")):
        photo(mac, pit, layer, name, "same name.jpg")
    storage = mac.attachment_storage
    real, moved = storage.durable_replace, []

    def cut(source, target):
        if moved:
            raise KeyboardInterrupt        # the power went
        moved.append(target)
        real(source, target)
    with patch.object(storage, "durable_replace", cut):
        try:
            archive(mac, [B, (30.5, 10), A], pit, was=[A, B, C])
        except KeyboardInterrupt:
            pass
    assert len(moved) == 1
    mac.start()
    mac.archive_lifecycle.recover_pending(pit, lambda _: (b"\x89PNG\r\n\x1a\nPNG", b"%PDF-1.4\nPDF"))
    assert filed(mac, pit) == {B: ["a"], (30.5, 10): ["b"], A: ["c"]}


def test_a_crash_before_the_old_folder_is_gone():
    [mac] = setup("Mac")
    pit = archive(mac, [A, B])
    photo(mac, pit, A, "a")
    was_there = mac.folder_of(pit) / "uploads/stratigraphy/062-045cm"
    with patch.object(mac.attachment_storage, "_drop_if_empty", side_effect=KeyboardInterrupt):
        try:
            archive(mac, [(62, 40), B], pit, was=[A, B])
        except KeyboardInterrupt:       # the power went
            pass
    assert was_there.is_dir() and not any(was_there.iterdir())
    mac.start()
    mac.archive_lifecycle.recover_pending(pit, lambda _: (b"\x89PNG\r\n\x1a\nPNG", b"%PDF-1.4\nPDF"))
    assert filed(mac, pit) == {(62, 40): ["a"]}
    # an empty folder of someone's own is none of CryoPit's
    own_folder = was_there.with_name("to sort")
    own_folder.mkdir(), was_there.mkdir()
    mac.attachment_storage.reconcile_site(pit, "local", full=False)
    assert own_folder.is_dir() and not was_there.exists()


def test_a_photo_that_someone_moved_or_that_is_open_elsewhere():
    [mac] = setup("Mac")
    pit = archive(mac, [A, B])
    path = photo(mac, pit, A, "a")
    elsewhere = path.parent.with_name("My favourites") / "best.jpg"
    elsewhere.parent.mkdir()
    path.rename(elsewhere)
    assert mac.attachment_storage.reconcile_site(pit, "local")["ok"]
    assert filed(mac, pit) == {A: ["a"]}
    # on Windows a photograph that is open in a viewer cannot be moved
    with patch.object(mac.attachment_storage, "durable_replace", side_effect=PermissionError(13, "in use")):
        archive(mac, [(62, 40), B], pit, was=[A, B])
    assert mac.sql("SELECT storage_status FROM attachments") == [("missing",)] and path.is_file()
    mac.attachment_storage.reconcile_site(pit, "local", full=False)
    assert filed(mac, pit) == {(62, 40): ["a"]}
    # a file that is not a photograph of this pit stays where it was put
    path = mac.folder_of(pit) / "uploads/stratigraphy/062-040cm"
    (path / "mine.jpg").write_bytes(b"mine")
    next(path.glob("a*.jpg")).unlink()
    mac.attachment_storage.reconcile_site(pit, "local", full=False)
    assert mac.sql("SELECT storage_status FROM attachments") == [("missing",)] and (path / "mine.jpg").is_file()


def test_a_photo_still_waiting_goes_along():
    [mac] = setup("Mac")
    wait = expect(mac, None, A, "p")
    pit = archive(mac, [A, B], waiting=[wait])

    def waiting():
        return mac.sql("SELECT top_cm,bottom_cm,status FROM attachment_uploads WHERE site_id=?", pit)
    archive(mac, [(62, 40), B], pit, was=[A, B], waiting=[{**wait, "bottom_cm": 40}])
    assert waiting() == [(62, 40, "pending")]
    # corrected on the laptop while the photograph waits in a phone, which then says where it had it
    archive(mac, [(62, 38), B], pit, was=[(62, 40), B])
    assert waiting() == [(62, 38, "pending")]
    archive(mac, [(62, 40), B], pit, waiting=[{**wait, "bottom_cm": 40}], note="the phone's version")
    assert waiting() == [(62, 40, "pending")]
    assert "category" in archive(mac, [(62, 40), B], pit, waiting=[{**wait, "category": "pitwall"}], ok=False)
    for n in range(20):
        photo(mac, pit, B, f"b{n}")
    assert "A layer can have 20 photos" in archive(mac, [(62, 40), B], pit, waiting=[{**wait, "top_cm": 45, "bottom_cm": 30.5}], ok=False)


def test_a_backup_copy_with_the_photo_is_not_replaced_by_one_without():
    [mac] = setup("Mac")
    pit = archive(mac, [A, B])
    photo(mac, pit, A, "a")
    drive = stick("KINGSTON")
    mac.keeper.choose(drive["path"])
    assert mac.round()["waiting"] == 0
    archive(mac, [(62, 40), B], pit, was=[A, B])
    next((mac.folder_of(pit) / "uploads").rglob("a.jpg")).unlink()
    status = mac.round()
    assert [p["message"][:40] for p in status["not_copied"]] == ["Ridge20260210 is missing a photo that th"], status
    # Restore takes it out of the older copy, to where its layer is now
    assert offers(status) == {"Mac": 1}
    assert add_all(mac, "Mac")["updated"] == 1
    assert filed(mac, pit) == {(62, 40): ["a"]} and mac.round(2)["waiting"] == 0
    assert not any(offers(mac.keeper.status()).values())


# ---- between two computers

def ana_and_ben(layers=(A, B, C), photos=((A, "a"), (B, "b"))):
    ana, ben = setup("Ana", "Ben")
    pit = archive(ana, layers)
    for layer, name in photos:
        photo(ana, pit, layer, name)
    assert add(ben, own(ana, pit))[0] == {"added": 1}
    return ana, ben, pit


def test_the_correction_reaches_someone_who_has_the_pit():
    ana, ben, pit = ana_and_ben()
    old = own(ben, pit)
    photo(ben, pit, A, "ben's")
    archive(ana, [(62, 40), (40, 30.5), C], pit, was=[A, B, C])
    assert add(ben, own(ana, pit))[0] == {"updated": 1}
    assert filed(ben, pit) == {(62, 40): ["a", "ben's"], (40, 30.5): ["b"]}
    assert add(ben, own(ana, pit))[0] == {"already": 1}
    # Ben's copy from before says nothing new to Ana; the one with his photograph does
    assert add(ana, old)[0] == {"already": 1}
    assert filed(ana, pit) == {(62, 40): ["a"], (40, 30.5): ["b"]}
    assert add(ana, own(ben, pit))[0] == {"updated": 1}
    assert filed(ana, pit) == filed(ben, pit)
    assert add(ana, own(ben, pit))[0] == {"already": 1}


def test_a_photo_that_was_added_to_the_layer_before_the_correction():
    ana, ben, pit = ana_and_ben()
    photo(ben, pit, A, "ben's"), photo(ben, pit, C, "deep")
    from_ben = own(ben, pit)
    archive(ana, [(62, 40), (40, 30.5), C], pit, was=[A, B, C])
    assert add(ana, from_ben)[0] == {"updated": 1}
    assert filed(ana, pit) == {(62, 40): ["a", "ben's"], (40, 30.5): ["b"], C: ["deep"]}
    assert add(ana, from_ben)[0] == {"already": 1}


def test_layers_that_changed_places_arrive_so():
    ana, ben, pit = ana_and_ben(photos=((A, "a"), (B, "b"), (A, "both"), (C, "c")))
    photo(ben, pit, A, "ben's")
    archive(ana, [(40, 20), (70, 40), C], pit, was=[A, B, C])
    assert add(ben, own(ana, pit))[0] == {"updated": 1}
    assert filed(ben, pit) == {(40, 20): ["a", "ben's", "both"], (70, 40): ["b"], C: ["c"]}


def test_where_no_photo_says_it_the_versions_do():
    # Ben's are the first of their layers, or the only one that both have is on two
    for photos in ((), ((A, "both"), (B, "both"))):
        ana, ben, pit = ana_and_ben(photos=photos)
        photo(ben, pit, A, "ben's"), photo(ben, pit, B, "ben's b")
        both, from_ben = [name for _, name in photos[:1]], own(ben, pit)
        archive(ana, [(62, 40), (40, 20), C], pit, was=[A, B, C])
        assert add(ben, own(ana, pit))[0] == {"updated": 1}
        assert filed(ben, pit) == {(62, 40): ["ben's", *both], (40, 20): ["ben's b", *both]}
        assert add(ben, own(ana, pit))[0] == {"already": 1}
        assert add(ana, from_ben)[0] == {"updated": 1} and filed(ana, pit) == filed(ben, pit)
        assert add(ana, from_ben)[0] == {"already": 1}


def test_a_thin_layer_and_a_slip_of_the_keys():
    for layers, corrected in (
            ([(100, 62), (62, 60), (60, 0)], [(100, 64.5), (64.5, 63), (63, 0)]),       # a crust, all of it higher up
            ([(100, 62), (62, 26), (26, 0)], [(100, 62), (62, 58), (58, 0)]),           # 26 was typed for 58
            ([(62, 60), (60, 44), (43, 0)], [(80, 62), (62, 60), (60, 41), (41, 0)])):  # one more, and no gap
        ana, ben, pit = ana_and_ben(layers, photos=())
        for number, layer in enumerate(layers):
            photo(ben, pit, layer, f"ben's {number}")
        shift = len(corrected) - len(layers)
        archive(ana, corrected, pit, was=[None] * shift + layers)
        assert add(ben, own(ana, pit))[0] == {"updated": 1}
        assert filed(ben, pit) == {layer: [f"ben's {n}"] for n, layer in enumerate(corrected[shift:])}, corrected


def test_a_photo_that_a_colleague_moved_by_hand_takes_no_other_along():
    ana, ben, pit = ana_and_ben(photos=((A, "a"),))
    photo(ana, pit, A, "ana's")
    delete(ben, pit, "a", A)
    photo(ben, pit, B, "a")
    archive(ben, [(62, 44), (44, 30.5), C], pit, was=[A, B, C])
    assert add(ana, own(ben, pit))[0] == {"updated": 1}
    assert filed(ana, pit) == {(62, 44): ["ana's"], (44, 30.5): ["a"]}


# One layer more, as near to the first two as can be: which one is new, nobody can know.
MORE = [(62, 50), (50, 40), (40, 30.5), C]


def test_what_nothing_says_stays_under_its_old_depth():
    for layers, stays in ((MORE, {A: ["a"], B: ["b"]}), ([(62, 54), (54, 45), B, C], {A: ["a"], B: ["b"]}),
                          ([(62, 58), (58, 43), (43, 30.5), C], {A: ["a"], (43, 30.5): ["b"]})):
        ana, ben, pit = ana_and_ben(photos=())
        photo(ben, pit, A, "a"), photo(ben, pit, B, "b")
        archive(ana, layers, pit)
        assert add(ben, own(ana, pit))[0] == {"updated": 1}
        assert filed(ben, pit) == stays and tip(ben, pit) == tip(ana, pit)
        assert add(ana, own(ben, pit))[0] == {"updated": 1} and filed(ana, pit) == stays


def test_what_a_photo_says_when_the_versions_do_not():
    def after(photos, ana_does, ben_does):
        ana, ben, pit = ana_and_ben(photos=photos)
        ben_does(ben, pit)
        archive(ana, MORE, pit, was=[A, None, B, C])
        ana_does(ana, pit)
        assert add(ben, own(ana, pit))[0] == {"updated": 1}
        return filed(ben, pit)

    def nothing(*_):
        pass
    assert after([(A, "a")], nothing, lambda ben, pit: photo(ben, pit, A, "ben's")) == {(62, 50): ["a", "ben's"]}
    # one that is on two layers says nothing about either
    assert after([(A, "two"), (B, "two")], lambda ana, pit: delete(ana, pit, "two", (40, 30.5)),
                 lambda ben, pit: photo(ben, pit, B, "ben's")) == {(62, 50): ["two"], B: ["ben's", "two"]}
    # nor does one that was moved by hand
    assert after([(A, "a")], nothing, lambda ben, pit: (delete(ben, pit, "a", A), photo(ben, pit, B, "a"),
                                                       photo(ben, pit, B, "ben's")))[B] == ["ben's"]


def delete(computer, pit, name, layer):
    [[number]] = computer.sql("SELECT attachment_id FROM attachments WHERE site_id=? AND sha256=? AND top_cm=?",
                              pit, sha(name), layer[0])
    assert computer.attachment_storage.begin_delete(pit, number, "local")["ok"]


def test_a_photo_that_was_put_on_another_layer_by_hand():
    ana, ben, pit = ana_and_ben(photos=((A, "a"), (A, "wrong layer")))
    delete(ana, pit, "wrong layer", A)
    photo(ana, pit, B, "wrong layer")
    archive(ana, [(62, 44), (44, 30.5), C], pit, was=[A, B, C])
    assert add(ben, own(ana, pit))[0] == {"updated": 1}
    assert filed(ben, pit) == filed(ana, pit) == {(62, 44): ["a"], (44, 30.5): ["wrong layer"]}
    # and when it is Ben's version that counts, Ana's stays where she put it
    ana, ben, pit = ana_and_ben(photos=((A, "a"), (A, "wrong layer")))
    delete(ana, pit, "wrong layer", A)
    photo(ana, pit, B, "wrong layer"), photo(ana, pit, B, "b")
    archive(ben, [(62, 44), (44, 30.5), C], pit, was=[A, B, C])
    assert add(ana, own(ben, pit))[0] == {"updated": 1}
    assert filed(ana, pit) == {(62, 44): ["a"], (44, 30.5): ["b", "wrong layer"]}
    assert add(ana, own(ben, pit))[0] == {"already": 1}


def test_a_photo_on_two_layers_that_were_both_corrected():
    ana, ben, pit = ana_and_ben(photos=((A, "two"), (B, "two")))
    photo(ben, pit, B, "ben's")
    delete(ana, pit, "two", B)
    archive(ana, [(62, 40), (40, 20), C], pit, was=[A, B, C])
    assert add(ben, own(ana, pit))[0] == {"updated": 1}
    assert filed(ben, pit) == {(62, 40): ["two"], (40, 20): ["ben's", "two"]}


def test_a_photo_that_both_have_under_an_old_depth_comes_once():
    for turn in ("same version", "Ana corrects again", "Ben's is newer"):
        ana, ben, pit = ana_and_ben(photos=())
        archive(ana, [(62, 40), (40, 30.5), C], pit)
        assert add(ben, own(ana, pit))[0] == {"updated": 1}
        photo(ana, pit, A, "old"), photo(ben, pit, A, "old"), photo(ana, pit, C, "deep")
        if turn == "Ana corrects again":
            archive(ana, [(62, 41), (41, 30.5), C], pit, was=[(62, 40), (40, 30.5), C])
        if turn == "Ben's is newer":
            archive(ben, [(62, 40), (40, 30.5), C], pit, note="ben")
        assert add(ben, own(ana, pit))[0] == {"updated": 1}, turn
        assert filed(ben, pit) == filed(ana, pit) == {A: ["old"], C: ["deep"]}, turn
        assert add(ben, own(ana, pit))[0] == {"already": 1}, turn


def test_a_photo_that_one_of_them_has_under_an_old_depth_joins_its_layer():
    def half_way():
        ana, ben, pit = ana_and_ben(photos=())
        archive(ana, [(62, 40), (40, 30.5), C], pit)
        assert add(ben, own(ana, pit))[0] == {"updated": 1}
        photo(ana, pit, A, "p"), photo(ben, pit, (62, 40), "p")
        return ana, ben, pit
    ana, ben, pit = half_way()      # the same version, and Ben's photograph is where it belongs
    drive = stick("KINGSTON")
    for laptop in (ana, ben):
        laptop.keeper.choose(drive["path"])
        laptop.round()
    assert offers(ana.round()) == {"Ben": 0} and offers(ben.round()) == {"Ana": 0}
    photo(ben, pit, C, "deep")
    assert add(ana, own(ben, pit))[0] == {"updated": 1}
    assert filed(ana, pit) == filed(ben, pit) == {(62, 40): ["p"], C: ["deep"]}
    ana, ben, pit = half_way()      # Ana's version is the newer one
    archive(ana, [(62, 40), (40, 30.5), C], pit, note="ana")
    assert add(ben, own(ana, pit))[0] == {"updated": 1} and filed(ben, pit) == {(62, 40): ["p"]}
    assert add(ana, own(ben, pit))[0] == {"updated": 1} and filed(ana, pit) == {(62, 40): ["p"]}


def test_a_photo_on_two_layers_keeps_both():
    # Ana's is on the second layer, as Ben's is, and on the first one too
    ana, ben, pit = ana_and_ben(photos=((B, "two"),))
    archive(ana, [(62, 40), (40, 30.5), C], pit, was=[A, B, C], note="ana")
    photo(ana, pit, (62, 40), "two", "again.jpg"), photo(ana, pit, (62, 40), "one")
    archive(ben, [(62, 38), (38, 30.5), C], pit, was=[A, B, C], note="ben")
    assert add(ana, own(ben, pit), keep="there")[0] == {"updated": 1}
    assert filed(ana, pit) == {(62, 38): ["one", "two"], (38, 30.5): ["two"]}
    assert add(ben, own(ana, pit))[0] == {"updated": 1} and filed(ben, pit) == filed(ana, pit)
    assert add(ana, own(ben, pit))[0] == {"already": 1}


def test_a_photo_deleted_from_the_wrong_layer_says_nothing_of_the_others():
    ana, ben, pit = ana_and_ben(photos=())
    photo(ana, pit, A, "p"), photo(ana, pit, A, "a")
    delete(ana, pit, "p", A)                    # it shows the second layer, where Ben has it
    photo(ben, pit, B, "p")
    archive(ben, [(62, 40), (40, 30.5), C], pit, was=[A, B, C])
    assert add(ana, own(ben, pit))[0] == {"updated": 1}
    assert filed(ana, pit) == {(62, 40): ["a"], (40, 30.5): ["p"]}
    # and when Ana took that layer out altogether
    ana, ben, pit = ana_and_ben(photos=())
    photo(ana, pit, A, "p")
    delete(ana, pit, "p", A)
    photo(ben, pit, B, "p")
    archive(ana, [B, C], pit, was=[B, C])
    assert add(ana, own(ben, pit))[0] == {"updated": 1} and filed(ana, pit) == {B: ["p"]}


def test_the_same_photo_on_two_layers():
    # It was on A and C. Ben took it off C, so for Ben it is A's alone, and stays so.
    ana, ben, pit = ana_and_ben(photos=((A, "two"), (C, "two"), (B, "b")))
    delete(ben, pit, "two", C)
    delete(ana, pit, "two", A)
    archive(ana, [(62, 40), (40, 30.5), C], pit, was=[A, B, C])
    assert add(ben, own(ana, pit))[0] == {"updated": 1}
    assert filed(ben, pit) == {(62, 40): ["two"], (40, 30.5): ["b"]}, "not taken for the one on C"
    assert add(ben, own(ana, pit))[0] == {"already": 1} == add(ana, own(ben, pit))[0]
    assert filed(ana, pit) == {C: ["two"], (40, 30.5): ["b"]}, "each keeps what was deleted deleted"


def test_a_photo_deleted_here_stays_deleted_under_the_new_depth_too():
    ana, ben, pit = ana_and_ben()
    [[number]] = ana.sql("SELECT attachment_id FROM attachments WHERE sha256=?", sha("a"))
    assert ana.attachment_storage.begin_delete(pit, number, "local")["ok"]
    from_ben = own(ben, pit)
    archive(ana, [(62, 40), (40, 30.5), C], pit, was=[A, B, C])
    assert add(ana, from_ben)[0] == {"already": 1}, "deleted under 62-45, and the layer is 62-40 now"
    assert filed(ana, pit) == {(40, 30.5): ["b"]}
    # Ben keeps his
    assert add(ben, own(ana, pit))[0] == {"updated": 1}
    assert filed(ben, pit) == {(62, 40): ["a"], (40, 30.5): ["b"]}
    assert add(ana, own(ben, pit))[0] == {"already": 1}


def test_a_deleted_photo_stays_deleted_when_nothing_says_where_its_layer_went():
    ana, ben, pit = ana_and_ben(photos=((A, "a"),))
    archive(ana, MORE, pit, was=[A, None, B, C])
    delete(ana, pit, "a", (62, 50))
    assert add(ana, own(ben, pit))[0] == {"already": 1} and filed(ana, pit) == {}
    ana, ben, pit = ana_and_ben(photos=((A, "a"),))
    archive(ana, MORE, pit, was=[A, None, B, C])
    delete(ben, pit, "a", A)
    assert add(ben, own(ana, pit))[0] == {"updated": 1} and filed(ben, pit) == {}
    assert add(ben, own(ana, pit))[0] == {"already": 1}


def test_a_deleted_photo_stays_deleted_whoever_the_next_copy_is_from():
    ana, ben, cleo = setup("Ana", "Ben", "Cleo")
    pit = archive(ana, [A, B, C])
    photo(ana, pit, A, "a"), photo(ana, pit, C, "c")
    for other in (ben, cleo):
        assert add(other, own(ana, pit))[0] == {"added": 1}
    delete(ana, pit, "a", A), delete(ben, pit, "a", A)
    archive(ana, [(62, 40), (40, 30.5), C], pit, was=[A, B, C])
    # Ana and Ben have the same photographs, but for the depth under which Ben deleted one
    assert add(cleo, own(ana, pit))[0] == {"updated": 1} == add(ben, own(ana, pit))[0]
    assert filed(cleo, pit) == {(62, 40): ["a"], C: ["c"]}
    add(ben, own(cleo, pit))
    assert filed(ben, pit) == {C: ["c"]}


def test_both_corrected_it_and_someone_chooses():
    for keep, layers, says in (("here", (62, 38), "ben"), ("there", (62, 40), "ana")):
        ana, ben, pit = ana_and_ben()
        photo(ana, pit, A, "ana's"), photo(ben, pit, A, "ben's")
        photo(ana, pit, C, "ana's c"), photo(ben, pit, C, "ben's c")        # none of C that both have
        archive(ana, [(62, 40), B, (30.5, 2)], pit, was=[A, B, C], note="ana")
        archive(ben, [(62, 38), B, (30.5, 1)], pit, was=[A, B, C], note="ben")
        assert add(ben, own(ana, pit), keep=keep)[0] == {"updated": 1}
        deep = (30.5, 1 if keep == "here" else 2)
        assert filed(ben, pit) == {layers: ["a", "ana's", "ben's"], B: ["b"], deep: ["ana's c", "ben's c"]}, keep
        assert json.loads(ben.sql("SELECT raw_json FROM sites")[0][0])["meta"]["comments"] == says
        assert add(ana, own(ben, pit))[0] == {"updated": 1}
        assert filed(ana, pit) == filed(ben, pit), keep


def test_an_older_copy_in_a_shared_backup_is_not_offered():
    ana, ben, pit = ana_and_ben()
    drive = stick("KINGSTON")
    for laptop in (ana, ben):
        laptop.keeper.choose(drive["path"])
        laptop.round()
    archive(ana, [(62, 40), (40, 30.5), C], pit, was=[A, B, C])
    ana.round()
    assert offers(ana.round()) == {"Ben": 0} and offers(ben.round()) == {"Ana": 1}
    assert add_all(ben, "Ana")["updated"] == 1
    assert filed(ben, pit) == filed(ana, pit)
    assert offers(ben.round()) == {"Ana": 0} and offers(ana.round()) == {"Ben": 0}
    [line] = ben.index(drive["path"])["pits"]
    assert line["layers"] == [[62, 40], [40, 30.5], [30.5, 0]]
    # an older and a newer copy of a pit in one email are one pit
    old = own(ana, pit)
    archive(ana, [(62, 41), (41, 30.5), C], pit, was=[(62, 40), (40, 30.5), C])
    assert add(ben, {"old.zip": old.read_bytes(), "new.zip": own(ana, pit).read_bytes()})[0] == {"updated": 1}
    assert filed(ben, pit) == {(62, 41): ["a"], (41, 30.5): ["b"]}


def test_a_photo_on_two_layers_that_lost_one_of_its_files():
    [mac] = setup("Mac")
    pit = archive(mac, [A, B, C])
    one, two = photo(mac, pit, A, "p"), photo(mac, pit, B, "p")
    for lost in (one, two):         # deleted in Finder: the other one has the same picture
        lost.unlink()
        mac.attachment_storage.reconcile_site(pit, "local", full=False)
        assert filed(mac, pit) == {A: ["p"], B: ["p"]}
    two.write_bytes(b"\xff\xd8\xffchanged"), one.unlink()     # not that one
    mac.attachment_storage.reconcile_site(pit, "local", full=False)
    assert not one.exists() and mac.sql("SELECT storage_status FROM attachments ORDER BY attachment_id") == [
        ("missing",), ("stored",)]


def test_a_lost_photo_comes_back_from_another_layer_of_the_copy():
    """It was put on another layer here, and its file was lost before the backup saw it."""
    [mac] = setup("Mac")
    drive = stick("KINGSTON")
    pit = archive(mac, [A, B, C])
    photo(mac, pit, A, "p"), photo(mac, pit, C, "c")
    mac.keeper.choose(drive["path"])
    assert mac.round()["state"] == "done"
    delete(mac, pit, "p", A)
    photo(mac, pit, B, "p").unlink()
    status = mac.round()
    assert [n["message"] for n in status["not_copied"]] == [STILL_THERE.replace("Skyway", "Ridge")], "the only one there is, is in the copy"
    assert offers(status) == {"Mac": 1} and add_all(mac, "Mac")["updated"] == 1
    assert filed(mac, pit) == {B: ["p"], C: ["c"]}
    status = mac.round()
    assert status["state"] == "done" and offers(status) == {}


def test_a_pit_with_many_photos_is_not_counted_twice():
    layers = [(n + 10, n) for n in range(80, -10, -10)]
    ana, ben, pit = ana_and_ben(layers, [(layer, f"{layer[0]}-{n}") for layer in layers for n in range(10)])
    shifted = [(top + 1, bottom + 1) for top, bottom in layers]
    drive = stick("KINGSTON")
    archive(ana, shifted, pit, was=layers)
    ana.keeper.choose(drive["path"])
    ana.round()
    assert offers(ben.round()) == {"Ana": 1}, "the pit would have 180 photographs, and 150 is the most"
    assert add_all(ben, "Ana")["updated"] == 1
    assert filed(ben, pit) == filed(ana, pit) and len(filed(ben, pit)) == 9
    # nor are those that Ben deleted, under the depth that they have at Ana's now
    ana, ben, pit = ana_and_ben(layers, [(layer, f"{layer[0]}-{n}") for layer in layers for n in range(16)])
    for layer in layers:
        delete(ben, pit, f"{layer[0]}-0", layer), delete(ben, pit, f"{layer[0]}-1", layer)
        photo(ben, pit, layer, f"ben's {layer[0]}")
    archive(ana, shifted, pit, was=layers)
    assert add(ben, own(ana, pit))[0] == {"updated": 1}, "144 of Ana's and 9 of Ben's, less 18"
    assert {len(names) for names in filed(ben, pit).values()} == {15}


def test_an_import_that_was_cut_off():
    for recover in (True, False):
        ana, ben, pit = ana_and_ben()
        photo(ben, pit, A, "ben's"), photo(ana, pit, B, "new")
        archive(ana, [(62, 40), (40, 30.5), C], pit, was=[A, B, C])
        path = own(ana, pit)
        with patch.object(ben.transfer, "check_files", side_effect=KeyboardInterrupt):
            try:
                add(ben, path)
            except KeyboardInterrupt:
                pass
        assert ben.sql("SELECT pending_export_folder IS NOT NULL FROM sites") == [(1,)]
        ben.start()
        if recover:
            ben.archive_lifecycle.recover_pending(pit, lambda _: (b"\x89PNG\r\n\x1a\nPNG", b"%PDF-1.4\nPDF"))
        else:
            for left in ben.data.glob(".cryopit-copy-*"):
                __import__("shutil").rmtree(left)
            assert add(ben, path)[0] == {"added": 1}
        assert filed(ben, pit) == {(62, 40): ["a", "ben's"], (40, 30.5): ["b", "new"]}, recover


def test_by_chance():
    """Two people correct, add and delete, and send each other the pit. Whoever
    adds the other's newer version agrees with them on every photograph."""
    for seed in range(12):
        rnd = random.Random(seed)
        ana, ben, pit = ana_and_ben(photos=((A, "a"), (A, "a2"), (B, "b"), (C, "c")))
        layers, names = [A, B, C], iter(f"p{n}" for n in range(99))
        for _turn in range(5):
            one, other = (ana, ben) if rnd.random() < .5 else (ben, ana)
            cuts = sorted({round(rnd.uniform(1, 99), 1) for _ in range(len(layers) - 1)}, reverse=True)
            if len(cuts) != len(layers) - 1:
                continue
            new = list(zip([rnd.choice([99.5, 100]), *cuts], [*cuts, 0]))
            rnd.shuffle(new)
            if rnd.random() < .5:
                photo(other, pit, rnd.choice(layers), next(names))
            archive(one, new, pit, was=layers)
            layers = new
            assert add(other, own(one, pit))[0] == {"updated": 1}, seed
            assert add(one, own(other, pit))[0].keys() <= {"updated", "already"}, seed
            assert filed(one, pit) == filed(other, pit), seed
            assert set(filed(one, pit)) <= set(layers), (seed, filed(one, pit), layers)
            assert add(one, own(other, pit))[0] == add(other, own(one, pit))[0] == {"already": 1}, seed


if __name__ == "__main__":
    passed = failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                passed += 1
                print("PASS", name)
            except BaseException as exc:
                if isinstance(exc, SystemExit):
                    raise
                failed += 1
                import traceback
                traceback.print_exc()
                print("FAIL", name)
    print(f"{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
