"""Cumulative archive integration tests without Flask.

Covers immutable site identity, refusal of a database CryoPit does not
recognise, recoverable first archive, recoverable re-archive folder renaming,
in-place attachment preservation, edit identity semantics, and the three-state
instrument contract.
"""
from __future__ import annotations

import contextlib
import importlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import types
import uuid
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="cryopit-archive-"))
os.environ["CRYOPIT_DATA_DIR"] = str(TMP)
DB_FILE = str(TMP / "cryopit.db")
EXPORTS_DIR = str(TMP / "exports")

PKG = "_cryopit_archive_test"
pkg = types.ModuleType(PKG)
pkg.__path__ = [str(ROOT / "cryopit")]
pkg.__version__ = "test"   # what the package root gives its modules
sys.modules[PKG] = pkg
_had_flask = "flask" in sys.modules
if not _had_flask:
    flask_stub = types.ModuleType("flask")
    flask_stub.request = types.SimpleNamespace(headers={})
    flask_stub.has_request_context = lambda: False
    sys.modules["flask"] = flask_stub
try:
    db = importlib.import_module(f"{PKG}.db")
    repository = importlib.import_module(f"{PKG}.repository")
    lifecycle = importlib.import_module(f"{PKG}.archive_lifecycle")
finally:
    if not _had_flask:
        sys.modules.pop("flask", None)


def payload(pid, campaign="WY2026", date="2026-02-10"):
    return {
        "meta": {
            "pit_id": pid, "campaign": campaign, "date": date,
            "location": "Grand Mesa", "site": "Upper Ridge",
            "total_depth": 100, "recorded_by": "A", "surveyors": "B",
            "density_resolution_method": "interval_precedence",
            "no_instruments": False, "no_tasks": False,
        },
        "weather": {}, "ground": {},
        "temperature": [{"height": 100, "temp": -8}, {"height": 0, "temp": -2}],
        "density": [{"top": 100, "bottom": 0, "a": 250, "b": 260, "c": None}],
        "lwc": [],
        "stratigraphy": [{"top": 100, "bottom": 0, "gtype": "RG",
                           "hardness": "1F", "wetness": "D",
                           "layer_density_a": 250, "layer_density_b": 260,
                           "layer_density": 255}],
        "ssa": [], "ssa_calibration": {},
        "instruments": [
            {"name": "SMP", "used": "Y", "sn": "S-1"},
            {"name": "Digital LWC", "used": "N", "sn": ""},
            {"name": "Lyte Probe", "used": None, "sn": ""},
        ],
        "attachment_manifest": [],
    }


def render_ok(_payload):
    return b"\x89PNG\r\n\x1a\nTEST", b"%PDF-1.4\nTEST"


def reset():
    for path in (Path(DB_FILE), TMP / "exports"):
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    db.init_db()


def one_site():
    conn = sqlite3.connect(DB_FILE)
    try:
        return conn.execute(
            "SELECT site_id,pit_id,export_folder,pending_export_folder FROM sites"
        ).fetchone()
    finally:
        conn.close()


def test_fresh_schema_uses_immutable_site_id():
    reset()
    conn = sqlite3.connect(DB_FILE)
    try:
        cols = conn.execute("PRAGMA table_info(sites)").fetchall()
        assert cols[0][1] == "site_id" and cols[0][5] == 1
        assert any(c[1] == "pit_id" and c[5] == 0 for c in cols)
        assert any(c[1] == "density_resolution_method" for c in cols)
        assert any(c[1] == "utm_hemisphere" for c in cols)
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        fk = conn.execute("PRAGMA foreign_key_list(attachments)").fetchall()
        assert any(row[3] == "site_id" and row[4] == "site_id" for row in fk)
    finally:
        conn.close()



def test_a_database_cryopit_does_not_recognise_is_refused_unchanged():
    # Both have a sites table: one keyed by pit_id alone, as the earliest
    # builds made it, and one from another program. Neither is opened.
    for name, sql in (
        ("pit-id-keyed.db", "CREATE TABLE sites(pit_id TEXT PRIMARY KEY, raw_json TEXT);"
                            "INSERT INTO sites VALUES('OLD','{}');"),
        ("other-app.db", "CREATE TABLE sites(name TEXT); CREATE TABLE visits(n INTEGER);"),
    ):
        path = TMP / name
        path.unlink(missing_ok=True)
        conn = sqlite3.connect(path)
        conn.executescript(sql)
        conn.close()
        before = path.read_bytes()
        try:
            db.init_db(str(path))
        except SystemExit as exc:
            assert "does not recognise" in str(exc) and name in str(exc)
        else:
            raise AssertionError(f"{name} was opened")
        assert path.read_bytes() == before, name


def test_first_archive_is_hidden_until_publication_finishes():
    reset()
    def fail(_payload):
        raise RuntimeError("injected render failure")
    with patch.object(__import__("logging").getLogger(lifecycle.__name__), "exception") as expected_log:
        result = lifecycle.archive_payload(payload("PENDING"), None, fail)
    expected_log.assert_called_once()
    assert result["ok"] is False and result["pending"] is True
    sid, _, export_folder, pending = one_site()
    assert export_folder is None and pending == "WY2026_PENDING_20260210"
    assert repository.search_pits(limit=10)["pits"] == []
    assert repository.list_pending_pits()[0]["site_id"] == sid

    recovered = lifecycle.recover_pending(sid, render_ok)
    assert recovered["ok"] and Path(recovered["folder"]).is_dir()
    assert repository.list_pending_pits() == []
    assert repository.search_pits(limit=10)["pits"][0]["site_id"] == sid


def test_first_archive_publishes_complete_folder_then_finalizes_db():
    reset()
    result = lifecycle.archive_payload(payload("FIRST"), None, render_ok)
    assert result["ok"] and result["updated"] is False
    folder = Path(result["folder"])
    assert len(list((folder / "csv").glob("*.csv"))) == 7
    assert (folder / "figures").is_dir() and (folder / "uploads").is_dir()
    assert (folder / ".cryopit-archive.json").is_file()
    site = one_site()
    assert site[0] == result["site_id"] and site[2] == folder.name and site[3] is None


def test_rearchive_renames_folder_and_preserves_attachments_in_place():
    reset()
    first = lifecycle.archive_payload(payload("EDIT"), None, render_ok)
    sid = first["site_id"]
    old = Path(first["folder"])
    photo = old / "uploads" / "stratigraphy" / "100-050cm" / "photo.jpg"
    photo.parent.mkdir(parents=True); photo.write_bytes(b"photo")
    conn = sqlite3.connect(DB_FILE)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("INSERT INTO attachments(attachment_id,site_id,category,filename,sha256,top_cm,bottom_cm) VALUES(?,?,?,?,?,?,?)",
                 (42, sid, "stratigraphy", "photo.jpg", "abc", 100, 50))
    conn.commit(); conn.close()

    changed = payload("EDIT-CORRECTED", campaign="NIVAL", date="2026-02-11")
    result = lifecycle.archive_payload(changed, sid, render_ok)
    assert result["ok"] and result["updated"] is True
    new = Path(result["folder"])
    assert not old.exists() and new.name == "NIVAL_EDIT-CORRECTED_20260211"
    assert (new / "uploads" / "stratigraphy" / "100-050cm" / "photo.jpg").read_bytes() == b"photo"
    conn = sqlite3.connect(DB_FILE)
    try:
        row = conn.execute("SELECT attachment_id,site_id,top_cm,bottom_cm FROM attachments").fetchone()
        assert row == (42, sid, 100.0, 50.0)
        assert conn.execute("SELECT pit_id FROM sites WHERE site_id=?", (sid,)).fetchone()[0] == "EDIT-CORRECTED"
    finally:
        conn.close()


def test_a_folder_no_pit_has_is_refused_before_anything_is_saved():
    reset()
    first = lifecycle.archive_payload(payload("COLLIDE"), None, render_ok)
    sid = first["site_id"]
    desired = "NEW_COLLIDE_20260211"
    Path(EXPORTS_DIR, desired).mkdir(parents=True)
    result = lifecycle.archive_payload(payload("COLLIDE", "NEW", "2026-02-11"), sid, render_ok)
    assert result["ok"] is False and not result.get("pending")
    assert f"A folder named {desired} is already in the exports folder" in result["msg"]
    # nothing was saved: the pit is as it was, listed and loadable
    assert repository.list_pending_pits() == []
    assert repository.search_pits(limit=10)["pits"][0]["site_id"] == sid
    loaded, err = repository.load_pit(sid)
    assert err is None and loaded["meta"]["campaign"] == "WY2026"


def test_pit_ids_that_fold_to_one_folder_are_refused():
    # safe_name keeps letters, digits, - and _; capitals are ignored on every
    # system, as macOS and Windows disks ignore them.
    for first_id, second_id in (("Pit 1", "Pit_1"), ("Ridge", "RIDGE"), ("Mesa-Ä", "Mesa-Ö")):
        reset()
        first = lifecycle.archive_payload(payload(first_id), None, render_ok)
        assert first["ok"], first
        second = lifecycle.archive_payload(payload(second_id), None, render_ok)
        assert second["ok"] is False and not second.get("pending"), second
        assert f"Pit ID “{second_id}” would share the folder" in second["msg"]
        assert f"with pit “{first_id}”" in second["msg"]
        conn = sqlite3.connect(DB_FILE)
        try:
            assert conn.execute("SELECT COUNT(*) FROM sites").fetchone()[0] == 1, "nothing saved"
        finally:
            conn.close()
        # another date is another folder
        assert lifecycle.archive_payload(payload(second_id, date="2026-02-11"), None, render_ok)["ok"]


def test_renaming_into_another_pits_folder_leaves_the_pit_as_it_was():
    reset()
    lifecycle.archive_payload(payload("Pit 1"), None, render_ok)
    second = lifecycle.archive_payload(payload("Pit 2"), None, render_ok)
    sid = second["site_id"]
    renamed = lifecycle.archive_payload(payload("Pit_1"), sid, render_ok)
    assert renamed["ok"] is False and not renamed.get("pending")
    assert "with pit “Pit 1”" in renamed["msg"]
    loaded, err = repository.load_pit(sid)
    assert err is None and loaded["meta"]["pit_id"] == "Pit 2"
    assert repository.list_pending_pits() == []
    # and it can still be archived
    again = lifecycle.archive_payload(payload("Pit 2"), sid, render_ok)
    assert again["ok"], again


def test_a_pit_can_change_only_the_capitals_of_its_id():
    reset()
    first = lifecycle.archive_payload(payload("ridge"), None, render_ok)
    sid = first["site_id"]
    result = lifecycle.archive_payload(payload("Ridge"), sid, render_ok)
    assert result["ok"], result
    names = [p.name for p in Path(EXPORTS_DIR).iterdir() if not p.name.startswith(".")]
    assert names == ["WY2026_Ridge_20260210"], names
    assert Path(result["folder"]).name == "WY2026_Ridge_20260210"


def test_new_form_cannot_overwrite_existing_pit_id():
    reset()
    first = lifecycle.archive_payload(payload("UNIQUE"), None, render_ok)
    duplicate = lifecycle.archive_payload(payload("UNIQUE"), None, render_ok)
    assert first["ok"] and duplicate["ok"] is False and duplicate["exists"] is True
    conn = sqlite3.connect(DB_FILE)
    try:
        assert conn.execute("SELECT COUNT(*) FROM sites").fetchone()[0] == 1
    finally:
        conn.close()


def test_a_first_archive_sent_twice_is_one_pit():
    # The answer to a first archive got lost (a phone put away, weak Wi-Fi), so
    # the form sends it again. The form names its new pit before it sends it.
    reset()
    form = payload("LOST"); form["new_site_id"] = str(uuid.uuid4())
    first = lifecycle.archive_payload(json.loads(json.dumps(form)), None, render_ok)
    assert first["ok"] and first["site_id"] == form["new_site_id"], first
    again = lifecycle.archive_payload(json.loads(json.dumps(form)), None, render_ok)
    assert again["ok"] and again["site_id"] == first["site_id"], again
    assert again["revision_id"] == first["revision_id"], "the same again is no new version"
    assert "new_site_id" not in repository.load_pit(first["site_id"])[0], "it is no part of the record"

    # Written on in between: it asks, as it does for a version from elsewhere.
    form["meta"]["comments"] = "one more line"
    asks = lifecycle.archive_payload(json.loads(json.dumps(form)), None, render_ok)
    assert not asks["ok"] and asks["changed"] and asks["site_id"] == first["site_id"], asks
    assert re.fullmatch(r"LOST was archived at \d\d:\d\d, and this form has changed since\.", asks["msg"]), asks["msg"]
    form["base_revision_id"] = asks["revision_id"]
    assert lifecycle.archive_payload(json.loads(json.dumps(form)), asks["site_id"], render_ok)["ok"]

    # Another form with this Pit ID is another pit, and so is another Pit ID in
    # this form: a second tab can start from the same draft.
    other = payload("LOST"); other["new_site_id"] = str(uuid.uuid4())
    assert lifecycle.archive_payload(other, None, render_ok).get("exists")
    other = payload("SECOND"); other["new_site_id"] = first["site_id"]
    second = lifecycle.archive_payload(other, None, render_ok)
    assert second["ok"] and second["site_id"] != first["site_id"], second
    # Nor does it reach another account's pit, or take an id that is none.
    with patch.object(repository, "current_user", lambda: "someone else"):
        assert repository.sent_before(form) is None
    for wrong in ("../../etc", "", 7, None, ["x"]):
        odd = payload(f"ODD{wrong!r}"); odd["new_site_id"] = wrong
        made = lifecycle.archive_payload(odd, None, render_ok)
        assert made["ok"] and str(uuid.UUID(made["site_id"])) == made["site_id"] != str(wrong), made
    with contextlib.closing(sqlite3.connect(DB_FILE)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM sites WHERE pit_id='LOST'").fetchone()[0] == 1


def test_instrument_three_states_survive_cumulative_build():
    reset()
    result = lifecycle.archive_payload(payload("TRISTATE"), None, render_ok)
    sid = result["site_id"]
    conn = sqlite3.connect(DB_FILE)
    try:
        states = dict(conn.execute("""SELECT i.name,si.used FROM site_instruments si
            JOIN instruments i USING(instrument_id) WHERE si.site_id=?""", (sid,)))
        assert states["SMP"] == "Y" and states["Digital LWC"] == "N"
        assert "Lyte Probe" in states and states["Lyte Probe"] is None
        raw = json.loads(conn.execute("SELECT raw_json FROM sites WHERE site_id=?", (sid,)).fetchone()[0])
        assert {x["name"]: x["used"] for x in raw["instruments"]}["Lyte Probe"] is None
    finally:
        conn.close()


def test_first_archive_recovers_after_publish_before_sqlite_finalize():
    reset()
    original = lifecycle.finalize_export
    lifecycle.finalize_export = lambda _sid, _folder: False
    try:
        failed = lifecycle.archive_payload(payload("FINALIZE"), None, render_ok)
    finally:
        lifecycle.finalize_export = original
    assert failed["ok"] is False and failed["pending"] is True
    sid, _, export_folder, pending = one_site()
    assert export_folder is None and pending == "WY2026_FINALIZE_20260210"
    final = Path(EXPORTS_DIR, pending)
    assert final.is_dir() and (final / ".cryopit-archive.json").is_file()

    recovered = lifecycle.recover_pending(sid, render_ok)
    assert recovered["ok"] and recovered["recovered"] is True
    assert one_site()[2:] == (pending, None)


def test_only_a_recovery_is_called_one():
    """Archiving with nothing changed (photographs alone, say) said "recovered
    interrupted operation", though nothing had been interrupted."""
    reset()
    first = lifecycle.archive_payload(payload("SAME"), None, render_ok)
    again = lifecycle.archive_payload(payload("SAME"), first["site_id"], render_ok)
    assert again["ok"] and again["updated"] and not again["recovered"], again

    original = lifecycle.finalize_export
    lifecycle.finalize_export = lambda _sid, _folder: False
    try:
        assert lifecycle.archive_payload(payload("SAME", date="2026-02-12"), first["site_id"], render_ok)["pending"]
    finally:
        lifecycle.finalize_export = original
    after = lifecycle.archive_payload(payload("SAME", date="2026-02-12"), first["site_id"], render_ok)
    assert after["ok"] and after["recovered"], after


def test_rearchive_recovers_when_directory_rename_already_happened():
    reset()
    first = lifecycle.archive_payload(payload("MOVED"), None, render_ok)
    sid = first["site_id"]
    old = Path(first["folder"])
    changed = payload("MOVED", "NEWCAMPAIGN", "2026-02-11")
    desired = lifecycle.derive_export_folder(changed)
    status, info = repository.save_pit(changed, site_id=sid,
                                       pending_export_folder=desired)
    assert status == "ok" and info["updated"] is True
    new = Path(EXPORTS_DIR, desired)
    os.rename(old, new)  # crash immediately after the filesystem rename

    recovered = lifecycle.recover_pending(sid, render_ok)
    assert recovered["ok"] and new.is_dir() and not old.exists()
    assert one_site()[2:] == (desired, None)


def test_a_kill_just_before_the_end_leaves_nothing_in_staging():
    reset()
    first = lifecycle.archive_payload(payload("SCRAP"), None, render_ok)
    sid, staging = first["site_id"], Path(EXPORTS_DIR, ".staging")
    remove = shutil.rmtree

    def killed(path, *how, **more):
        if Path(path).parent.name == ".staging":
            raise KeyboardInterrupt
        remove(path, *how, **more)
    with patch.object(lifecycle.shutil, "rmtree", killed):
        try:
            lifecycle.archive_payload(payload("SCRAP", date="2026-02-12"), sid, render_ok)
        except KeyboardInterrupt:
            pass
    assert list(staging.iterdir()), "it was killed when the files were in place already"
    assert lifecycle.recover_pending(sid, render_ok)["ok"]
    assert not list(staging.iterdir()), list(staging.iterdir())


def test_rearchive_recovers_when_rename_has_not_happened():
    reset()
    first = lifecycle.archive_payload(payload("NOTMOVED"), None, render_ok)
    sid = first["site_id"]
    old = Path(first["folder"])
    changed = payload("NOTMOVED", "NEWCAMPAIGN", "2026-02-11")
    desired = lifecycle.derive_export_folder(changed)
    status, _ = repository.save_pit(changed, site_id=sid,
                                    pending_export_folder=desired)
    assert status == "ok" and old.is_dir()

    recovered = lifecycle.recover_pending(sid, render_ok)
    new = Path(EXPORTS_DIR, desired)
    assert recovered["ok"] and new.is_dir() and not old.exists()
    assert one_site()[2:] == (desired, None)


def test_archive_retry_returns_pending_conflict_instead_of_raising():
    reset()
    first = lifecycle.archive_payload(payload("RETRYCONFLICT"), None, render_ok)
    sid = first["site_id"]
    changed = payload("RETRYCONFLICT", "NEW", "2026-02-11")
    desired = lifecycle.derive_export_folder(changed)
    # A pending re-archive whose folder then turned up on disk: archive_payload
    # checks before saving, so the state is made here directly.
    status, _ = repository.save_pit(json.loads(json.dumps(changed)), site_id=sid,
                                    pending_export_folder=desired)
    assert status == "ok"
    Path(EXPORTS_DIR, desired).mkdir(parents=True)

    retry = lifecycle.archive_payload(changed, sid, render_ok)
    assert retry["ok"] is False and retry["pending"] is True
    assert "are both in exports" in retry["msg"], retry["msg"]


def test_density_resolution_method_is_required_validated_and_persists():
    reset()
    p = payload("DENSITYMETHOD")
    p["meta"]["density_resolution_method"] = "depth_grid_averaging"
    result = lifecycle.archive_payload(p, None, render_ok)
    assert result["ok"]
    sid = result["site_id"]

    conn = sqlite3.connect(DB_FILE)
    try:
        method, raw = conn.execute(
            "SELECT density_resolution_method,raw_json FROM sites WHERE site_id=?",
            (sid,)).fetchone()
    finally:
        conn.close()
    assert method == "depth_grid_averaging"
    assert json.loads(raw)["meta"]["density_resolution_method"] == "depth_grid_averaging"
    loaded, err = repository.load_pit(sid)
    assert err is None and loaded["meta"]["density_resolution_method"] == "depth_grid_averaging"

    # A pit names its method: none is filled in, and an unknown one is refused.
    reset()
    for pid, method in (("DENSITYNONE", None), ("DENSITYBAD", "not-a-method")):
        p = payload(pid)
        p["meta"]["density_resolution_method"] = method
        status, msg = repository.save_pit(p)
        assert status == "error", pid
        assert msg == ("Density resolution method must be interval_precedence "
                       "or depth_grid_averaging."), msg
    conn = sqlite3.connect(DB_FILE)
    try:
        assert conn.execute("SELECT COUNT(*) FROM sites").fetchone()[0] == 0
    finally:
        conn.close()



def test_a_version_archived_elsewhere_is_not_replaced_unseen():
    reset()
    first = lifecycle.archive_payload(payload("SHARED"), None, render_ok)
    sid, opened = first["site_id"], first["revision_id"]
    laptop = payload("SHARED"); laptop["meta"]["comments"] = "wind crust at 62 cm"
    phone = payload("SHARED"); phone["meta"]["surveyors"] = "B, C"
    for form in (laptop, phone):
        form["base_revision_id"] = opened
    saved = lifecycle.archive_payload(laptop, sid, render_ok)
    assert saved["ok"] and saved["revision_id"] != opened
    refused = lifecycle.archive_payload(phone, sid, render_ok)
    assert refused["ok"] is False and refused["changed"] is True, refused
    assert refused["revision_id"] == saved["revision_id"]
    assert "SHARED was archived from another window or device at " in refused["msg"], refused["msg"]
    loaded, _ = repository.load_pit(sid)
    assert loaded["meta"]["comments"] == "wind crust at 62 cm", "the laptop's version stands"
    assert "base_revision_id" not in loaded, "how it was archived is not part of the record"
    # Told, the phone may replace it, naming the version it replaces.
    phone["base_revision_id"] = refused["revision_id"]
    replaced = lifecycle.archive_payload(phone, sid, render_ok)
    assert replaced["ok"], replaced
    assert repository.load_pit(sid)[0]["meta"]["surveyors"] == "B, C"


def test_a_retry_or_the_same_edit_twice_is_no_change():
    reset()
    first = lifecycle.archive_payload(payload("RETRY"), None, render_ok)
    sid, opened = first["site_id"], first["revision_id"]
    edit = payload("RETRY"); edit["meta"]["comments"] = "checked"
    edit["base_revision_id"] = opened
    assert lifecycle.archive_payload(edit, sid, render_ok)["ok"]
    # The answer never reached the form, so it sends the same again from the
    # revision it opened; a second tab made the very same edit.
    again = lifecycle.archive_payload(json.loads(json.dumps(edit)), sid, render_ok)
    assert again["ok"], again


def test_rows_with_nothing_recorded_are_not_archived():
    """A position with no reading records nothing: "Fill every" makes them and
    a skipped height leaves one. They are left out of raw_json (which the form
    reloads from), the tables, and the published CSVs; a reading with no
    position is kept, as it is not empty."""
    reset()
    p = payload("UNMEASURED")
    p["temperature"] = [{"height": 100, "temp": -8}, {"height": 50, "temp": None},
                        {"height": None, "temp": -3.5}, {"height": 0, "temp": -2}]
    p["density"] = [{"top": 100, "bottom": 50, "a": 250, "b": None, "c": None},
                    {"top": 50, "bottom": 0, "a": None, "b": None, "c": None}]
    p["lwc"] = [{"top": 100, "bottom": 90, "a": None, "b": None}]
    p["ssa"] = [{"height": 30, "signal": None, "reflectance": None, "ssa": None,
                 "grain_type": "RG", "comments": ""},
                {"height": 20, "signal": None, "reflectance": None, "ssa": None,
                 "grain_type": "RG", "comments": "crust"}]
    p["instruments"] = [{"name": "SSA / NIR Box", "sn": "", "used": "Y"}]
    result = lifecycle.archive_payload(p, None, render_ok)
    assert result["ok"], result
    loaded, err = repository.load_pit(result["site_id"])
    assert err is None
    assert [r["height"] for r in loaded["temperature"]] == [100, None, 0]
    assert [(r["top"], r["bottom"]) for r in loaded["density"]] == [(100, 50)]
    assert loaded["lwc"] == []
    assert [r["height"] for r in loaded["ssa"]] == [20], "a note is something recorded"
    csv = next((Path(result["folder"]) / "csv").glob("*emperature*.csv")).read_text(encoding="utf-8")
    assert "\n50," not in csv and "\n100," in csv

if __name__ == "__main__":
    db.init_db()
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for test in tests:
        test()
        print("PASS", test.__name__)
    print(f"{len(tests)} archive integration tests passed")

