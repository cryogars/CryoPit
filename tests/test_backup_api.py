"""The backup folder as the page sees it: /api/backup, and when it runs at all.

Run:  python3 tests/test_backup_api.py
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="cryopit-backup-api-"))
DATA = TMP / "data"
for name in [k for k in os.environ if k.startswith("CRYOPIT_")]:
    del os.environ[name]
os.environ.update({"CRYOPIT_DATA_DIR": str(DATA), "CRYOPIT_ALLOWED_HOSTS": "pits.example.edu"})

from cryopit import backup_folder, backup_places, make_app, web  # noqa: E402

web._render_figures = lambda payload: (b"\x89PNG\r\n\x1a\nPNG", b"%PDF-1.4\nPDF")
app = make_app()
app.config["TESTING"] = True
client = app.test_client()

STICK = TMP / "KINGSTON"
STICK.mkdir()
backup_places.drives = lambda: [backup_places._place(STICK, "KINGSTON", "drive")] if STICK.is_dir() else []
backup_places.clouds = lambda: []
backup_places.computer_name = lambda: "Field laptop"
PHONE = {"REMOTE_ADDR": "192.0.2.7"}        # an address no computer has as its own

TOKEN = re.search(r"const CSRF_TOKEN = '([^']+)'", client.get("/").get_data(as_text=True)).group(1)


def get(path, **extra):
    r = client.get(path, **extra)
    return r.status_code, r.get_json()


def post(path, body, **extra):
    r = client.post(path, json=body, headers={"X-CryoPit-CSRF": TOKEN}, **extra)
    return r.status_code, r.get_json()


def fresh():
    keeper = backup_folder.keeper = backup_folder.BackupFolder()
    keeper.round()
    return keeper


def archive(site, date="2026-02-10"):
    status, body = post("/api/archive", {
        "meta": {"pit_id": f"{site.replace(' ', '')}{date.replace('-', '')}", "campaign": "WY2026",
                 "date": date, "location": "Grand Mesa", "site": site, "total_depth": 100,
                 "recorded_by": "A", "surveyors": "B", "density_resolution_method": "interval_precedence"},
        "weather": {}, "ground": {}, "temperature": [], "density": [], "lwc": [], "ssa": [],
        "stratigraphy": [], "instruments": [], "ssa_calibration": {}, "attachment_manifest": []})
    assert status == 200 and body["ok"], body
    return body["site_id"]


def test_a_server_for_several_people_has_no_backup_folder():
    backup_folder.keeper = None
    assert get("/api/backup") == (200, {"ok": True, "state": "none"})
    for path in ("place", "now", "add", "hide"):
        status, body = post(f"/api/backup/{path}", {"path": str(STICK), "source": "x"})
        assert status == 404 and not body["ok"] and body["msg"], body
    assert get("/api/backup/folders")[0] == 404
    assert not list(STICK.iterdir())
    archive("Before")       # and archiving does not miss it


def test_choosing_a_place_keeps_every_pit_there():
    keeper = fresh()
    status, body = get("/api/backup?places=1")
    assert status == 200 and (body["state"], body["here"], body["place"]) == ("off", True, None), body
    assert [(p["name"], p["chosen"]) for p in body["places"]] == [("KINGSTON", False)]
    assert "places" not in get("/api/backup")[1], "listed only for the page that shows them"
    status, body = post("/api/backup/place", {"path": body["places"][0]["path"]})
    assert (status, body) == (200, {"ok": True})
    keeper.round()
    body = get("/api/backup?places=1")[1]
    assert (body["state"], body["waiting"], body["place"]["name"]) == ("done", 0, "KINGSTON"), body
    assert [p["chosen"] for p in body["places"]] == [True]
    assert [p.name for p in (STICK / "CryoPit backup/Field laptop").glob("*.zip")] \
        == ["WY2026_Before20260210_20260210.zip"]
    # Off again: the copies stay, and nothing more is copied.
    assert post("/api/backup/place", {"path": None})[0] == 200
    keeper.round()
    assert get("/api/backup")[1]["state"] == "off"
    assert len(list((STICK / "CryoPit backup/Field laptop").glob("*.zip"))) == 1


def test_a_place_that_cannot_be_used_says_why():
    fresh()
    for path, says in ((str(TMP / "gone"), "not there any more"), ("notes", "not there any more"),
                       (5, "not there any more"), (str(DATA / "exports"), "outside CryoPit-data")):
        status, body = post("/api/backup/place", {"path": path})
        assert status == 409 and says in body["msg"], (path, body)
    assert get("/api/backup")[1]["state"] == "off"
    status, body = post("/api/backup/add", {"source": "nothing"})
    assert status == 409 and "Is the drive connected?" in body["msg"], body
    assert post("/api/backup/hide", {"source": "nothing"})[0] == 200


def test_the_place_is_chosen_at_the_computer_itself():
    """Its drives and folders are the computer's: a phone sees how the backup
    stands, not which folders the computer has."""
    keeper = fresh()
    assert post("/api/backup/place", {"path": str(STICK)})[0] == 200
    keeper.round()
    for elsewhere in ({"environ_base": PHONE},
                      {"base_url": "http://pits.example.edu"}):     # through a proxy on this computer
        body = get("/api/backup?places=1", **elsewhere)[1]
        assert body["here"] is False and "places" not in body, body
        assert body["place"] == {"name": "KINGSTON", "kind": "drive", "in": ""}, body
        status, body = post("/api/backup/place", {"path": None}, **elsewhere)
        assert status == 403 and "computer CryoPit runs on" in body["msg"], body
        assert get("/api/backup/folders", **elsewhere)[0] == 403
        assert post("/api/backup/hide", {"source": "x"}, **elsewhere)[0] == 200
    body = get("/api/backup")[1]
    assert (body["here"], body["place"]["path"]) == (True, str(STICK)), body


def test_every_change_is_copied_soon():
    keeper = fresh()
    post("/api/backup/place", {"path": str(STICK)})
    keeper.round()
    assert keeper._due is None and get("/api/backup")[1]["state"] == "done"
    site_id = archive("After")
    assert keeper._due is not None
    assert get("/api/backup")[1]["state"] == "copying", "said at once, not after the wait"
    keeper.round()
    assert get("/api/backup")[1]["pits"] == 2
    assert len(list((STICK / "CryoPit backup/Field laptop").glob("*.zip"))) == 2
    for path in ("/api/pits", "/api/backup"):
        get(path)
    assert keeper._due is None, "reading changes nothing"
    assert post(f"/api/pit/{site_id}/delete", {})[0] == 200
    assert keeper._due is not None
    keeper.round()
    assert len(list((STICK / "CryoPit backup/Field laptop").glob("*.zip"))) == 2, "Recently Deleted keeps its copy"
    assert post(f"/api/deleted/{site_id}/delete", {})[0] == 200
    keeper.round()
    assert len(list((STICK / "CryoPit backup/Field laptop").glob("*.zip"))) == 1


def test_without_auto_backup_only_back_up_now_copies():
    """Back up automatically is off: the page says so, and has the button."""
    keeper = fresh()
    assert get("/api/backup")[1]["auto"] is True, "it copies by itself unless told not to"
    status, body = post("/api/backup/auto", {"on": False}, environ_base=PHONE)
    assert status == 403 and "computer CryoPit runs on" in body["msg"], "set where the place is chosen"
    assert get("/api/backup")[1]["auto"] is True
    for on in (False, True, False):
        assert post("/api/backup/auto", {"on": on}) == (200, {"ok": True})
        assert get("/api/backup")[1]["auto"] is on
    keeper.choose(None)
    keeper.round()
    assert (get("/api/backup")[1]["state"], keeper.auto) == ("off", False)
    status, body = post("/api/backup/now", {})
    assert (status, body["msg"]) == (409, "Choose a place first."), body
    assert post("/api/backup/place", {"path": str(STICK)})[0] == 200
    keeper.round()
    shelf = STICK / "CryoPit backup/Field laptop"
    before = len(list(shelf.glob("*.zip")))
    archive("By hand")
    keeper.round()
    body = get("/api/backup")[1]
    assert (body["auto"], body["state"], body["waiting"]) == (False, "done", 1), body
    assert len(list(shelf.glob("*.zip"))) == before
    assert post("/api/backup/now", {}, environ_base=PHONE) == (200, {"ok": True}), "from a phone too"
    assert get("/api/backup")[1]["state"] == "copying"
    keeper.round()
    assert get("/api/backup")[1]["waiting"] == 0 and len(list(shelf.glob("*.zip"))) == before + 1


def test_a_request_needs_the_page_it_comes_from():
    keeper = fresh()
    keeper.choose(None)
    for path in ("place", "auto", "now", "add", "hide"):
        r = client.post(f"/api/backup/{path}", json={"path": str(STICK), "source": "x", "on": True})
        assert r.status_code == 403, (path, r.status_code)
    assert get("/api/backup")[1]["state"] == "off"


def test_folders_are_shown_one_level_at_a_time():
    fresh()
    home = TMP / "home"
    for name in ("Documents/Field notes", "Desktop", ".hidden"):
        (home / name).mkdir(parents=True, exist_ok=True)
    (home / "a file.txt").write_text("x")
    kept, os.environ["HOME"], os.environ["USERPROFILE"] = os.environ.get("HOME"), str(home), str(home)
    drives = backup_places.drives
    backup_places.drives = lambda: drives() + [backup_places._place(TMP / "disc", "INSTALLER", "drive", False)]
    try:
        top = get("/api/backup/folders")[1]
        assert [f["name"] for f in top["folders"]] == ["home", "KINGSTON"] and top["path"] == ""
        inside = get("/api/backup/folders", query_string={"in": top["folders"][0]["path"]})[1]
        assert [f["name"] for f in inside["folders"]] == ["Desktop", "Documents"], inside
        assert (inside["name"], inside["up"]) == ("home", "")
        deeper = get("/api/backup/folders", query_string={"in": inside["folders"][1]["path"]})[1]
        assert ([f["name"] for f in deeper["folders"]], deeper["up"]) == (["Field notes"], str(home)), deeper
        for wrong in ("Documents", str(home / "gone"), str(home / "a file.txt"), "\0"):
            status, body = get("/api/backup/folders", query_string={"in": wrong})
            assert status == 409 and body["msg"] == "That folder is not there any more.", (wrong, body)
    finally:
        backup_places.drives = drives
        os.environ["HOME"] = kept or ""
        os.environ.pop("USERPROFILE")


# Start CryoPit with stand-ins for Waitress and for the thread.
START = r'''
import sys, types
sys.modules["waitress"] = types.SimpleNamespace(serve=lambda app, **kw: None)
import cryopit.__main__ as entry
entry._preflight_bind = lambda: None
entry.backup_folder.BackupFolder.start = lambda self: print("backup folder started")
entry.main([])
'''


def test_it_runs_on_a_persons_own_computer_only():
    sso = {"CRYOPIT_TRUST_PROXY_AUTH": "true", "CRYOPIT_SECRET_KEY": "x" * 40}
    for extra, runs in (({}, True), (sso, False), ({"CRYOPIT_ENABLE_EDIT": "false"}, False),
                        ({"CRYOPIT_ENABLE_BACKUP": "false"}, False)):
        env = {**{k: v for k, v in os.environ.items() if not k.startswith("CRYOPIT_")}, **extra,
               "PYTHONPATH": str(ROOT), "CRYOPIT_DATA_DIR": tempfile.mkdtemp(prefix="cryopit-backup-start-")}
        out = subprocess.run([sys.executable, "-c", START], cwd=ROOT, env=env, text=True,
                             capture_output=True, timeout=60)
        assert out.returncode == 0, out.stderr
        assert ("backup folder started" in out.stdout) is runs, (extra, out.stdout)


if __name__ == "__main__":
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for test in tests:
        test()
        print("PASS", test.__name__)
    print(f"{len(tests)} backup API tests passed")
