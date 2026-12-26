"""Pits by email as the page asks for it: /api/send and /api/add.

Run:  python3 tests/test_mail_api.py
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
TMP = Path(tempfile.mkdtemp(prefix="cryopit-mail-api-"))
for name in [k for k in os.environ if k.startswith("CRYOPIT_")]:
    del os.environ[name]
os.environ.update({"CRYOPIT_DATA_DIR": str(TMP / "data"), "CRYOPIT_RATE_LIMIT_UPLOADS_PER_MINUTE": "10000",
                   "CRYOPIT_RATE_LIMIT_WRITES_PER_MINUTE": "1000"})

from cryopit import backup_folder, backup_places, make_app, web                      # noqa: E402
from cryopit.config import EXPORT_DIR                                                # noqa: E402

web._render_figures = lambda payload: (b"\x89PNG\r\n\x1a\nPNG", b"%PDF-1.4\nPDF")
backup_places.drives = lambda: [backup_places._place(TMP / "STICK", "STICK", "drive")] if (TMP / "STICK").is_dir() else []
backup_places.clouds = lambda: []
backup_places.computer_name = lambda: "Zoë’s laptop"
app = make_app()
app.config["TESTING"] = True
client = app.test_client()
TOKEN = re.search(r"const CSRF_TOKEN = '([^']+)'", client.get("/").get_data(as_text=True)).group(1)
HEADERS = {"X-CryoPit-CSRF": TOKEN}
backup_folder.keeper = backup_folder.BackupFolder()         # someone's own computer

import test_backup_folder as elsewhere                                               # noqa: E402


def post(path, body=None, **extra):
    r = client.post(path, json=body or {}, headers=HEADERS, **extra)
    return r.status_code, r.get_json()


def ok(path, body=None):
    status, said = post(path, body)
    assert status == 200 and said["ok"], (path, said)
    return said


def pit(site, density=250, **more):
    return {"meta": {"pit_id": f"{site.replace(' ', '')}20260210", "campaign": "WY2026", "date": "2026-02-10",
                     "location": "Grand Mesa", "site": site, "total_depth": 100, "recorded_by": "A", "surveyors": "B",
                     "density_resolution_method": "interval_precedence"},
            "weather": {}, "ground": {}, "temperature": [], "lwc": [], "ssa": [], "stratigraphy": [],
            "density": [{"top": 100, "bottom": 0, "a": density, "b": density + 5, "c": None},
                        {"top": 50, "bottom": 40, "a": None, "b": None, "c": None}],
            "instruments": [], "ssa_calibration": {}, **more}


def archive(site, density=250, photo=None, **more):
    """A new pit, with one photograph of its wall when given: its bytes."""
    rows = [{"queue_id": str(uuid.uuid4()), "category": "pitwall", "filename": "wall.jpg"}] if photo else []
    said = ok("/api/archive", pit(site, density, **more, attachment_manifest=rows))
    for row in rows:
        r = client.post(f"/api/attach/{said['site_id']}", headers=HEADERS, content_type="multipart/form-data",
                        data={"category": "pitwall", "queue_id": row["queue_id"],
                              "file": (io.BytesIO(b"\xff\xd8\xff" + photo), "wall.jpg")})
        assert r.status_code == 200, r.get_json()
    return {"site_id": said["site_id"], "base_revision_id": said["revision_id"]}


def forget(*sites):
    """Deleted for good: as on a computer that never had them."""
    for site_id in sites:
        ok(f"/api/pit/{site_id}/delete"), ok(f"/api/deleted/{site_id}/delete")


def make(ids, **how):
    said = ok("/api/send", {"site_ids": ids, **how})
    for n in range(said["of"]):
        ok(f"/api/send/{said['id']}/pit/{n}")
    done = ok(f"/api/send/{said['id']}/done")
    r = client.get(f"/api/send/{said['id']}")
    assert r.status_code == 200 and len(r.data) == done["size"] and r.mimetype == "application/zip"
    r.close()       # it has gone out: Windows deletes no file that is open
    return r, done, said["id"]


def arrive(files, size=100_000):
    """[(name, bytes)] -> its id, and what was found."""
    key, whole = ok("/api/add")["id"], b"".join(data for _, data in files)
    for at in range(0, len(whole), size):
        r = client.post(f"/api/add/{key}/piece?at={at}", data=whole[at:at + size], headers=HEADERS,
                        content_type="application/octet-stream")
        assert r.status_code == 200, r.get_json()
    return key, ok(f"/api/add/{key}/look", {"files": [[name, len(data)] for name, data in files]})


def left_behind():
    data = Path(EXPORT_DIR).parent
    return [p.name for p in data.glob(".cryopit-copy-*")]


def test_one_pits_own_file_can_be_passed_on():
    held = archive("Skyway", photo=b"one")
    r, _, _ = make([held["site_id"]])
    with zipfile.ZipFile(io.BytesIO(r.data)) as whole:
        assert sorted(whole.namelist()) == ["Read me.txt", "WY2026_Skyway20260210_20260210.zip"]
        own = whole.read("WY2026_Skyway20260210_20260210.zip")
    names = zipfile.ZipFile(io.BytesIO(own)).namelist()
    assert "cryopit.json" in names and len([n for n in names if n.startswith("uploads/")]) == 1, names
    forget(held["site_id"])
    key, found = arrive([("WY2026_Skyway20260210_20260210.zip", own)])
    assert found["left_out"] == [] and found["pits"] == [{"site_id": held["site_id"], "site": "Skyway",
                                                          "date": "2026-02-10", "made_on": "Zoë’s laptop"}], found
    assert ok(f"/api/add/{key}/pit/0") == {"ok": True, "result": "added", "message": "New pit.", "photos_left_out": 0}
    ok(f"/api/add/{key}/done")
    key, found = arrive([("a.zip", own)])
    assert ok(f"/api/add/{key}/pit/0")["result"] == "already"
    ok(f"/api/add/{key}/done")
    forget(held["site_id"])


def test_send_and_add_through_the_page():
    first, second = archive("Skyway", photo=os.urandom(500_000))["site_id"], archive("County Line")["site_id"]
    pits = {p["site_id"]: p for p in client.get("/api/send").get_json()["pits"]}
    assert set(pits) == {first, second} and pits[first]["photos"] == 1 and pits[second]["photo_bytes"] == 0
    r, done, key = make([first, second])
    assert done["pits"] == [first, second] or done["pits"] == [second, first]
    assert done["name"].startswith("Zoë’s laptop 2 pits 20") and done["left_out"] == []
    assert "filename*=UTF-8''Zo%C3%AB%E2%80%99s%20laptop%202%20pits" in r.headers["Content-Disposition"], r.headers
    assert client.get(f"/api/send/{key}").data == r.data, "asked for twice, as Safari does"
    assert [p["sent"] for p in pits.values()] == [None, None]
    assert client.post(f"/api/send/{key}/sent", json={}).status_code == 403, "without its token"
    ok(f"/api/send/{key}/sent")
    again = client.get("/api/send").get_json()["pits"]
    assert all(p["whole"] and re.fullmatch(r"20\d\d-\d\d-\d\dT\d\d:\d\d:\d\dZ", p["sent"]) for p in again), again
    small, less, _ = make([first, second], photos=False)
    assert len(small.data) < 60_000 < len(r.data)
    ok(f"/api/send/{key}/cancel")
    assert client.get(f"/api/send/{key}").status_code == 404
    forget(first, second)
    key, found = arrive([(less["name"], small.data)], size=7000)
    assert [ok(f"/api/add/{key}/pit/{n}")["photos_left_out"] for n in range(2)] == [
        1 if p["site"] == "Skyway" else 0 for p in found["pits"]]
    ok(f"/api/add/{key}/done")
    key, found = arrive([(done["name"], r.data)])
    said = {found["pits"][n]["site"]: ok(f"/api/add/{key}/pit/{n}")["result"] for n in range(2)}
    assert said == {"Skyway": "updated", "County Line": "already"}, said
    ok(f"/api/add/{key}/done")
    assert not left_behind()
    forget(first, second)


def test_the_command_answers_in_a_sentence():
    """As someone types it. Python then has transfer.py twice, as the program and as
    the module that the others import, each with errors of its own."""
    archive("Skyway")
    file = TMP / "everyone.zip"

    def command(*words, data=TMP / "data"):
        r = subprocess.run([sys.executable, "-m", "cryopit.transfer", "--data-dir", str(data), *words,
                            "--output", str(file)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        said = [line for line in r.stderr.splitlines() if " is unavailable" not in line]    # what Windows lacks
        return r.returncode, r.stdout.strip(), "\n".join(said)
    assert command("export", "--everyone") == (0, f"Created {file} with 1 pit(s).", "")
    assert command("export", "--owner", "nobody") == (2, "", "NOT DONE: There are no archived pits of nobody here.")
    wrong = (TMP / "wrong").resolve()
    wrong.mkdir()
    assert command("export", "--everyone", data=wrong) == (
        2, "", f"NOT DONE: There are no pits in {wrong}. Is that the CryoPit data folder?")
    assert not list(wrong.iterdir()), "and it leaves nothing there"


def test_a_server_for_several_people_is_nobodys_computer():
    keeper, backup_folder.keeper = backup_folder.keeper, None
    try:
        ids = [archive("Skyway")["site_id"], archive("County Line")["site_id"]]
        r, done, _ = make(ids)
        assert done["name"].startswith("CryoPit 2 pits 20"), done
        forget(*ids)
        key, found = arrive([(done["name"], r.data)])
        assert [p["made_on"] for p in found["pits"]] == ["", ""], found
        assert [ok(f"/api/add/{key}/pit/{n}")["result"] for n in range(2)] == ["added", "added"]
        ok(f"/api/add/{key}/done")
        forget(*ids)
    finally:
        backup_folder.keeper = keeper


def test_what_a_browser_can_get_wrong():
    site_id = archive("Skyway")["site_id"]
    for path, body, status in (
            ("/api/send", {}, 400), ("/api/send", {"site_ids": "x"}, 400), ("/api/send", {"site_ids": [5]}, 400),
            ("/api/send", {"site_ids": []}, 409), ("/api/send/nope/pit/0", {}, 409), ("/api/send/nope/done", {}, 409),
            ("/api/send/nope/cancel", {}, 409), ("/api/send/nope/sent", {}, 409),
            ("/api/add/nope/look", {"files": []}, 409),
            ("/api/add/nope/look", {}, 400), ("/api/add/nope/look", {"files": ["x"]}, 400),
            ("/api/add/nope/pit/0", {}, 409), ("/api/add/nope/done", {}, 409)):
        assert post(path, body)[0] == status, (path, body, post(path, body))
    key = ok("/api/add")["id"]
    for query in ("", "?at=x", "?at=-1"):
        assert client.post(f"/api/add/{key}/piece{query}", data=b"x", headers=HEADERS).status_code == 400
    assert client.post(f"/api/add/{key}/piece?at=0", data=b"x" * (17 << 20), headers=HEADERS).status_code == 413
    assert client.post(f"/api/add/{key}/piece?at=0", data=b"x").status_code == 403, "without its token"
    assert ok(f"/api/add/{key}/look", {"files": []}) == {"ok": True, "pits": [], "left_out": [], "deleted": 0}
    ok(f"/api/add/{key}/done")
    # none could go: it says why
    shutil.rmtree(next(Path(EXPORT_DIR).glob("WY2026_Skyway*")) / "figures")
    said = ok("/api/send", {"site_ids": [site_id]})
    ok(f"/api/send/{said['id']}/pit/0")
    status, body = post(f"/api/send/{said['id']}/done")
    assert status == 409 and body["msg"].startswith("Skyway20260210 is missing its CSV files or figures."), body
    forget(site_id)


def test_the_choice_between_two_versions():
    """From an email, and from the Backup page."""
    site_id = archive("Skyway")["site_id"]
    [ben] = elsewhere.setup("Ben")
    outbox = {"owner": "local", "db_path": ben.keeper.db, "export_dir": ben.keeper.exports}
    with zipfile.ZipFile(io.BytesIO(make([site_id])[0].data)) as zf:
        (TMP / "from-ana.zip").write_bytes(zf.read(zf.namelist()[1]))
    assert ben.receive.add(TMP / "from-ana.zip", **outbox)["result"] == "added"
    ben.archive("Skyway", density=400, site_id=site_id)
    held = client.get(f"/api/load/{site_id}").get_json()
    changed = pit("Skyway", 300, site_id=site_id, base_revision_id=held["revision_id"], attachment_manifest=[])
    changed["meta"].update(comments="Wind slab", total_depth=101)
    ok("/api/archive", changed)

    def told(key):
        said = ok(f"/api/add/{key}/pit/0")
        assert (said["result"], said["more"]) == ("both", 0) and said["here"] and said["there"], said
        assert [d["what"] for d in said["differs"]] == ["Total depth", "Pit notes", "Density 100–0 cm"], said
        assert said["differs"][2] == {"what": "Density 100–0 cm", "here": "300, 305 kg/m³", "there": "400, 405 kg/m³"}
    ben.send.write(TMP / "from-ben.zip", [site_id], made_on="Ben", **outbox)
    key, found = arrive([("from-ben.zip", (TMP / "from-ben.zip").read_bytes())])
    told(key)
    # on the drive it is the same
    (TMP / "STICK").mkdir()
    elsewhere.DRIVES.append(elsewhere.place(TMP / "STICK"))
    ben.keeper.choose(str(TMP / "STICK")), ben.round()
    keeper = backup_folder.keeper = backup_folder.BackupFolder()
    keeper.round()
    [source] = client.get("/api/backup").get_json()["sources"]
    [blocked] = source["blocked"]
    assert (blocked["message"], blocked["site_id"]) == ("Changed here and in the copy.", site_id), blocked
    status, body = post("/api/backup/compare", {"source": source["id"], "site_id": "nope"})
    assert status == 409 and "not there any more" in body["msg"], body
    other = ok("/api/backup/compare", {"source": source["id"], "site_id": site_id})
    assert other["pits"][0]["made_on"] == "Ben"
    told(other["id"])
    said = ok(f"/api/add/{other['id']}/pit/0", {"keep": "there"})
    assert said["result"] == "updated"
    assert client.get(f"/api/load/{site_id}").get_json()["pit"]["density"][0]["a"] == 400
    assert ok(f"/api/add/{key}/pit/0")["result"] == "already", "and in the email it is settled too"
    keeper.round()
    assert client.get("/api/backup").get_json()["sources"][0]["blocked"] == []
    ok(f"/api/add/{key}/done"), ok(f"/api/add/{other['id']}/done")
    # the drive was pulled out meanwhile
    keeper._both["x", "y"] = TMP / "STICK" / "gone.zip"
    status, body = post("/api/backup/compare", {"source": "x", "site_id": "y"})
    assert status == 409 and body["msg"] == backup_folder.UNREAD and not left_behind(), body
    forget(site_id)
    shutil.rmtree(TMP / "STICK")


def test_a_server_where_pits_cannot_be_opened():
    """There nobody sees whose pits there are, so nobody sends or adds any."""
    env = {**os.environ, "CRYOPIT_ENABLE_EDIT": "false", "CRYOPIT_DATA_DIR": str(TMP / "locked")}
    script = """
import re
from cryopit import make_app
c = make_app().test_client()
t = re.search(r"const CSRF_TOKEN = '([^']+)'", c.get("/").get_data(as_text=True)).group(1)
h = {"X-CryoPit-CSRF": t}
print(c.get("/api/send").status_code, c.post("/api/send", json={"site_ids": ["x"]}, headers=h).status_code,
      c.post("/api/add", json={}, headers=h).status_code)
"""
    out = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env, capture_output=True, text=True)
    assert out.stdout.split() == ["403", "403", "403"], (out.stdout, out.stderr[-2000:])


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]

if __name__ == "__main__":
    import traceback
    failed, wanted = 0, sys.argv[1:]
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
            forget(*(p["site_id"] for p in client.get("/api/send").get_json()["pits"]))
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
        shutil.rmtree(elsewhere.TMP, ignore_errors=True)
    print(f"{len(TESTS) - failed} passed, {failed} failed")
    raise SystemExit(1 if failed else 0)
