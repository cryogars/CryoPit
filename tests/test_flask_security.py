"""Full Flask boundary and security tests.

These deliberately use real routes and two authenticated identities. They are
skipped only when the deployment environment has not installed Flask.
"""
from __future__ import annotations

import contextlib
import errno
import hashlib
import io
import os
import re
import shutil
import time
import sqlite3
import sys
import tempfile
import threading
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch

try:
    import flask  # noqa: F401
except ImportError:
    raise SystemExit("Flask is required: install requirements.lock before running this suite")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="cryopit-flask-"))
DB_FILE = str(TMP / "cryopit.db")
EXPORTS_DIR = str(TMP / "exports")
os.environ.update({
    "CRYOPIT_DATA_DIR": str(TMP),
    "CRYOPIT_ENABLE_EDIT": "true",
    "CRYOPIT_TRUST_PROXY_AUTH": "true",
    "CRYOPIT_AUTH_HEADER": "X-Remote-User",
    "CRYOPIT_SECRET_KEY": "flask-test-secret-0123456789-abcdefghijklmnopqrstuvwxyz",
    "CRYOPIT_MAX_BODY_MB": "4",
    "CRYOPIT_ATTACHMENT_MAX_MB": "1",
    "CRYOPIT_RATE_LIMIT_WRITES_PER_MINUTE": "1000",
    "CRYOPIT_RATE_LIMIT_UPLOADS_PER_MINUTE": "1000",
    "CRYOPIT_RATE_LIMIT_PREVIEWS_PER_MINUTE": "1000",
    "CRYOPIT_ALLOWED_HOSTS": "pits.example.edu, Field-Server.",
})

from cryopit import make_app  # noqa: E402
import cryopit.web as web  # noqa: E402
from cryopit.fileutil import DISK_AWAY, DISK_FULL  # noqa: E402

# Keep boundary tests fast and deterministic; plotting has its own suite.
web._render_figures = lambda payload: (b"test-png", b"test-pdf")
app = make_app()
app.config["TESTING"] = True

@app.get("/api/test-boom")
def _boom():
    raise RuntimeError("/srv/secret/cryopit.db should never be returned")

client = app.test_client()


def identity(user):
    return {"X-Remote-User": user}


def token_for(user):
    response = client.get("/", headers=identity(user))
    assert response.status_code == 200
    match = re.search(r"const CSRF_TOKEN = '([^']+)'", response.get_data(as_text=True))
    assert match
    return match.group(1)


TOKENS = {u: token_for(u) for u in ("alice-subject", "bob-subject")}


def headers(user, *, csrf=False, **extra):
    out = identity(user)
    if csrf:
        out["X-CryoPit-CSRF"] = TOKENS[user]
    out.update(extra)
    return out


def pit(pid, site):
    return {
        "meta": {"pit_id": pid, "location": "Grand Mesa", "site": site,
                 "campaign": "WY2026", "date": "2026-02-10", "total_depth": 100,
                 "recorded_by": "Recorder", "surveyors": "Observer",
                 "density_resolution_method": "interval_precedence"},
        "weather": {}, "ground": {}, "temperature": [], "density": [],
        "lwc": [], "ssa": [], "stratigraphy": [], "instruments": [],
        "ssa_calibration": {}, "attachment_manifest": [],
    }


def archive(user, payload):
    response = client.post("/api/archive", json=payload, headers=headers(user, csrf=True))
    body = response.get_json()
    assert response.status_code == 200 and body["ok"], body
    return body["site_id"]


ALICE_ID = archive("alice-subject", pit("ALICE-001", "Alice Ridge"))
BOB_ID = archive("bob-subject", pit("BOB-001", "Bob Ridge"))


def test_proxy_auth_fails_closed_but_health_is_public():
    assert client.get("/").status_code == 401
    assert client.get("/api/pits").status_code == 401
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200


def test_security_headers_are_on_page_api_and_health():
    for response in (
        client.get("/", headers=headers("alice-subject")),
        client.get("/api/pits", headers=headers("alice-subject")),
        client.get("/healthz"),
    ):
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        policy = response.headers["Content-Security-Policy"]
        assert "frame-ancestors 'none'" in policy and "http" not in policy, "nothing from another server"
        assert response.headers["Referrer-Policy"] == "no-referrer"
        assert response.headers.get("X-Request-ID")


def test_cross_site_api_and_missing_csrf_are_rejected():
    cross = client.get("/api/pits", headers=headers(
        "alice-subject", **{"Sec-Fetch-Site": "cross-site"}))
    assert cross.status_code == 403
    no_token = client.post("/api/archive", json=pit("NO-TOKEN", "No Token"),
                           headers=headers("alice-subject"))
    assert no_token.status_code == 403
    wrong_owner_token = headers("alice-subject")
    wrong_owner_token["X-CryoPit-CSRF"] = TOKENS["bob-subject"]
    wrong = client.post("/api/archive", json=pit("WRONG-TOKEN", "Wrong Token"),
                        headers=wrong_owner_token)
    assert wrong.status_code == 403


def test_only_known_host_names_are_answered():
    # A page can give a name of its own this computer's address (DNS
    # rebinding) and then reach CryoPit as itself, same-origin: the name is
    # what tells it apart.
    for base in ("http://rebind.attacker.example:8502", "http://localhost.attacker.example"):
        for path in ("/", "/api/pits", "/api/csrf-token", f"/api/load/{ALICE_ID}"):
            response = client.get(path, base_url=base, headers=headers(
                "alice-subject", **{"Sec-Fetch-Site": "same-origin"}))
            assert response.status_code == 400, (base, path, response.status_code)
            assert b"does not answer to the name" in response.data, response.data
        write = client.post("/api/archive", base_url=base, json=pit("REBOUND", "Rebound"),
                            headers=headers("alice-subject", **{"X-CryoPit-CSRF": TOKENS["alice-subject"]}))
        assert write.status_code == 400, write.status_code
    for base in ("http://localhost:8502", "http://LOCALHOST.:8502", "http://127.0.0.1:8502",
                 "http://[::1]:8502", "http://192.168.1.20:8502", "http://pits.example.edu",
                 "http://field-server:8502"):
        response = client.get("/api/pits", base_url=base, headers=headers("alice-subject"))
        assert response.status_code == 200, (base, response.status_code)
    # Health checks answer under any name: they say nothing about pits.
    assert client.get("/healthz", base_url="http://lb-probe.internal").status_code == 200


def test_changes_name_the_revision_they_were_opened_at():
    loaded = client.get(f"/api/load/{ALICE_ID}", headers=headers("alice-subject")).get_json()
    assert loaded["ok"] and loaded["revision_id"], loaded
    changed = dict(loaded["pit"], site_id=ALICE_ID, attachment_manifest=[])
    missing = client.post("/api/archive", json=changed, headers=headers("alice-subject", csrf=True))
    assert missing.status_code == 400 and "base_revision_id" in missing.get_json()["msg"]
    changed["meta"] = dict(changed["meta"], comments="checked twice")
    stale = dict(changed, base_revision_id="00000000-0000-0000-0000-000000000000")
    refused = client.post("/api/archive", json=stale, headers=headers("alice-subject", csrf=True))
    assert refused.status_code == 409 and refused.get_json()["changed"] is True
    assert refused.get_json()["revision_id"] == loaded["revision_id"]
    ok = client.post("/api/archive", json=dict(changed, base_revision_id=loaded["revision_id"]),
                     headers=headers("alice-subject", csrf=True))
    assert ok.status_code == 200 and ok.get_json()["revision_id"] != loaded["revision_id"]


def test_each_user_searches_only_their_own_pits():
    alice = client.get("/api/pits", headers=headers("alice-subject")).get_json()
    bob = client.get("/api/pits", headers=headers("bob-subject")).get_json()
    assert [p["pit_id"] for p in alice["pits"]] == ["ALICE-001"]
    assert [p["pit_id"] for p in bob["pits"]] == ["BOB-001"]
    assert "BOB-001" not in repr(alice)
    assert "ALICE-001" not in repr(bob)


def test_known_site_id_cannot_cross_owner_boundary():
    load = client.get(f"/api/load/{BOB_ID}", headers=headers("alice-subject")).get_json()
    assert load["ok"] is False and "Bob Ridge" not in repr(load)

    changed = pit("BOB-HIJACK", "Hijacked")
    changed["site_id"] = BOB_ID
    changed["base_revision_id"] = None
    update = client.post("/api/archive", json=changed,
                         headers=headers("alice-subject", csrf=True)).get_json()
    assert update["ok"] is False

    attachments = client.get(f"/api/attachments/{BOB_ID}",
                             headers=headers("alice-subject")).get_json()
    assert "bob" not in repr(attachments).lower()


def _install_bob_secret_attachment():
    conn = sqlite3.connect(DB_FILE)
    try:
        folder = conn.execute("SELECT export_folder FROM sites WHERE site_id=?", (BOB_ID,)).fetchone()[0]
        rel = Path("uploads") / "pitwall" / "bob-secret.jpg"
        path = Path(EXPORTS_DIR) / folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\xff\xd8\xffbob-secret")
        cur = conn.execute(
            "INSERT INTO attachments(site_id,category,filename,sha256,storage_status,pending_delete) "
            "VALUES(?,?,?,?,?,0)",
            (BOB_ID, "pitwall", "bob-secret.jpg", "a" * 64, "stored"),
        )
        conn.commit()
        return cur.lastrowid, path
    finally:
        conn.close()


BOB_ATTACHMENT_ID, BOB_ATTACHMENT_PATH = _install_bob_secret_attachment()


def test_cross_owner_copy_and_delete_do_not_disclose_or_modify_a_pit():
    alice, bob = (headers(who, csrf=True) for who in ("alice-subject", "bob-subject"))

    def copy(who, **how):
        key = client.post("/api/send", json={"site_ids": [BOB_ID], **how}, headers=who).get_json()["id"]
        client.post(f"/api/send/{key}/pit/0", json={}, headers=who)
        return key, client.post(f"/api/send/{key}/done", json={}, headers=who)
    for owner in ("local", "bob-subject"):  # a pit from before anyone signed in is not hers either
        with contextlib.closing(sqlite3.connect(DB_FILE)) as conn, conn:
            conn.execute("UPDATE sites SET owner=? WHERE site_id=?", (owner, BOB_ID))
        for how in ({}, {"photos": False}):
            key, made = copy(alice, **how)  # she asks for his pit, by its id
            assert made.status_code == 409 and "ob" not in made.get_json()["msg"], (owner, how, made.get_json())
            assert client.get(f"/api/send/{key}", headers=alice).status_code == 404
    key, made = copy(bob, photos=False)     # and for the file he made of it
    assert made.status_code == 200, made.get_json()
    assert client.get(f"/api/send/{key}", headers=alice).status_code == 404
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/send/{key}", headers=bob).data)) as zf:
        assert any("BOB-001" in name for name in zf.namelist()), zf.namelist()

    deletion = client.post(f"/api/attachment/{BOB_ID}/{BOB_ATTACHMENT_ID}/delete",
                           headers=headers("alice-subject", csrf=True))
    assert deletion.status_code in {404, 409}
    assert BOB_ATTACHMENT_PATH.exists()


def test_photos_are_shown_to_their_owner_only():
    from PIL import Image
    record = pit("ALICE-PHOTOS", "Alice Photos")
    queued = {name: str(uuid.uuid4()) for name in ("a.jpg", "b.png", "s.pdf")}
    record["attachment_manifest"] = [
        {"queue_id": q, "category": "sheet" if name == "s.pdf" else "pitwall", "filename": name, "mime_type": "",
         "size_bytes": None, "sha256": None, "top_cm": None, "bottom_cm": None} for name, q in queued.items()]
    site_id = archive("alice-subject", record)
    exif = Image.Exif(); exif[0x0112] = 6                    # taken with the phone upright
    def picture(kind, size=(1600, 900), **how):
        out = io.BytesIO(); Image.new("RGB", size, (200, 30, 30)).save(out, kind, **how); return out.getvalue()
    def attach(name, data, category="pitwall"):
        r = client.post(f"/api/attach/{site_id}", data={"category": category, "queue_id": queued[name],
                        "file": (io.BytesIO(data), name)},
                        headers=headers("alice-subject", csrf=True), content_type="multipart/form-data")
        assert r.status_code == 200, r.get_data(as_text=True)
        return r.get_json()["attachment_id"]
    whole = picture("JPEG", exif=exif)
    jpeg, png, pdf = attach("a.jpg", whole), attach("b.png", picture("PNG")), attach("s.pdf", b"%PDF-1.4\nx", "sheet")
    get = lambda user, aid, q="": client.get(f"/api/attachment/{site_id}/{aid}{q}", headers=headers(user))

    full = get("alice-subject", jpeg)
    assert full.status_code == 200 and full.data == whole and full.mimetype == "image/jpeg"
    assert "no-cache" in full.headers["Cache-Control"] and full.headers["X-Content-Type-Options"] == "nosniff"
    for aid, upright in ((jpeg, (180, 320)), (png, (320, 180))):
        small = get("alice-subject", aid, "?small")
        assert small.status_code == 200 and small.mimetype == "image/jpeg"
        assert Image.open(io.BytesIO(small.data)).size == upright
    assert get("alice-subject", pdf).mimetype == "application/pdf"
    assert get("alice-subject", pdf, "?small").status_code == 415

    # the address in the list names these very bytes, so the browser may keep them
    listed = client.get(f"/api/attachments/{site_id}", headers=headers("alice-subject")).get_json()["attachments"]
    v = next(a["v"] for a in listed if a["attachment_id"] == jpeg)
    kept = get("alice-subject", jpeg, f"?v={v}&small").headers["Cache-Control"]
    assert "immutable" in kept and "private" in kept
    assert "immutable" not in get("alice-subject", jpeg, "?v=000000000000").headers["Cache-Control"]

    # nobody else's, whatever pit it is asked under; nor one that is not there
    for q in ("", "?small"):
        assert get("bob-subject", jpeg, q).status_code == 404
        assert client.get(f"/api/attachment/{BOB_ID}/{BOB_ATTACHMENT_ID}{q}", headers=headers("alice-subject")).status_code == 404
        assert client.get(f"/api/attachment/{site_id}/{BOB_ATTACHMENT_ID}{q}", headers=headers("alice-subject")).status_code == 404
        assert get("alice-subject", 999999, q).status_code == 404
    assert get("bob-subject", BOB_ATTACHMENT_ID).status_code == 404
    # a damaged one opens as it is, and has no small picture
    assert client.get(f"/api/attachment/{BOB_ID}/{BOB_ATTACHMENT_ID}?small", headers=headers("bob-subject")).status_code == 415


def test_cross_owner_recovery_is_denied_without_disclosure():
    conn = sqlite3.connect(DB_FILE)
    try:
        conn.execute("UPDATE sites SET pending_export_folder='pending-bob' WHERE site_id=?", (BOB_ID,))
        conn.commit()
    finally:
        conn.close()
    with patch.object(__import__("logging").getLogger(web.__name__), "warning") as expected_log:
        response, unknown = [client.post(f"/api/recover/{site_id}", headers=headers("alice-subject", csrf=True))
                             for site_id in (BOB_ID, "00000000-0000-4000-8000-000000000000")]
    assert expected_log.call_count == 2
    assert response.status_code == unknown.status_code == 409
    assert response.get_json() == unknown.get_json() == {"ok": False, "msg": "Pit not found."}


def test_page_renderer_substitutes_owner_specific_csrf_before_return():
    alice = web._render_form("alice-subject")
    bob = web._render_form("bob-subject")
    assert "__CSRF_TOKEN__" not in alice and "__CSRF_TOKEN__" not in bob
    a = re.search(r"const CSRF_TOKEN = '([^']+)'", alice)
    b = re.search(r"const CSRF_TOKEN = '([^']+)'", bob)
    assert a and b and a.group(1) != b.group(1)


def test_a_backup_at_work_holds_changes_and_readiness():
    """A change waits for the few seconds a backup needs, and is refused only
    when that takes longer. Reading goes on."""
    import threading
    from cryopit.storage_lifecycle import maintenance
    app = client.application
    archive = lambda pid: client.post("/api/archive", json=pit(pid, "Maintenance"),
                                      headers=headers("alice-subject", csrf=True))
    wait, app.config["MAINTENANCE_WAIT_SECONDS"] = app.config["MAINTENANCE_WAIT_SECONDS"], 0
    try:
        with maintenance(EXPORTS_DIR):
            assert client.get("/readyz").status_code == 503
            assert archive("MAINT").status_code == 503
            assert client.get("/api/pits", headers=headers("alice-subject")).status_code == 200
    finally:
        app.config["MAINTENANCE_WAIT_SECONDS"] = wait
    assert client.get("/readyz").status_code == 200

    started, done = threading.Event(), []
    def backup():
        with maintenance(EXPORTS_DIR):
            started.set()
            time.sleep(0.5)
            done.append(True)
    at_work = threading.Thread(target=backup)
    at_work.start()
    started.wait()
    assert archive("WAITED").status_code == 200 and done
    at_work.join()


def test_malformed_identity_fails_closed():
    # Werkzeug correctly refuses CR/LF header construction before Flask sees
    # it, so transport-impossible values belong in normalize_identity tests.
    # A zero-width format character is transport-safe, visually ambiguous in
    # logs, and must still fail closed through the real HTTP boundary.
    response = client.get("/api/pits", headers={"X-Remote-User": "alice\u200badmin"})
    assert response.status_code == 401


def test_attachment_upload_streaming_route_stores_and_cleans_inbound_scratch():
    good = b"\xff\xd8\xff" + b"test-photo" * 1000
    bad = b"not-a-real-jpeg" * 100
    good_q = str(uuid.uuid4())
    bad_q = str(uuid.uuid4())
    payload = pit("UPLOAD-LIMIT", "Upload Limit")
    payload["attachment_manifest"] = [
        {"queue_id": good_q, "category": "pitwall", "filename": "good.jpg",
         "mime_type": "image/jpeg", "size_bytes": len(good),
         "sha256": hashlib.sha256(good).hexdigest(), "top_cm": None, "bottom_cm": None},
        {"queue_id": bad_q, "category": "pitwall", "filename": "bad.jpg",
         "mime_type": "image/jpeg", "size_bytes": len(bad),
         "sha256": hashlib.sha256(bad).hexdigest(), "top_cm": None, "bottom_cm": None},
    ]
    site_id = archive("alice-subject", payload)

    stored = client.post(
        f"/api/attach/{site_id}",
        data={"category": "pitwall", "queue_id": good_q,
              "file": (io.BytesIO(good), "good.jpg")},
        headers=headers("alice-subject", csrf=True),
        content_type="multipart/form-data",
    )
    assert stored.status_code == 200 and stored.get_json()["ok"]

    rejected = client.post(
        f"/api/attach/{site_id}",
        data={"category": "pitwall", "queue_id": bad_q,
              "file": (io.BytesIO(bad), "bad.jpg")},
        headers=headers("alice-subject", csrf=True),
        content_type="multipart/form-data",
    )
    assert rejected.status_code == 415

    scratch = Path(EXPORTS_DIR) / ".upload-staging"
    assert not scratch.exists() or not list(scratch.glob("*.upload.part"))


def test_a_photo_that_finds_no_room_says_so_and_can_be_sent_again():
    data, queue_id = b"\xff\xd8\xff" + b"room" * 1000, str(uuid.uuid4())
    payload = pit("NO-ROOM", "No Room")
    payload["attachment_manifest"] = [{"queue_id": queue_id, "category": "pitwall", "filename": "wall.jpg"}]
    site_id = archive("alice-subject", payload)

    def post(path, **form):
        return client.post(path, data=form or None, headers=headers("alice-subject", csrf=True),
                           content_type="multipart/form-data" if form else None)

    def send():
        return post(f"/api/attach/{site_id}", category="pitwall", queue_id=queue_id, file=(io.BytesIO(data), "wall.jpg"))
    full = OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
    for step in ("adopt_staged_file", "recover_upload"):    # on its way in, and into the pit's folder
        with patch.object(web, step, side_effect=full):
            told = send()
        assert told.status_code == 500 and told.get_json()["msg"] == DISK_FULL, (step, told.get_json())
    stored = send().get_json()
    assert stored["ok"], stored
    with patch.object(web, "begin_delete", side_effect=full):
        assert post(f"/api/attachment/{site_id}/{stored['attachment_id']}/delete").get_json()["msg"] == DISK_FULL


def test_a_data_folder_that_is_gone_is_said_and_none_is_made():
    """Its drive was pulled out, or someone moved it while CryoPit was open. Home got no
    answer at all, and Archive made a second, empty folder in its place."""
    if os.name == "nt":
        return                  # there, a folder in use cannot be moved
    site_id = archive("alice-subject", pit("AWAY", "Away"))
    h, elsewhere, told = headers("alice-subject", csrf=True), TMP.with_name(f"{TMP.name}-elsewhere"), []

    def ask():
        for path in ("pits", "earlier", "workspace", "deleted", "backup", "send", f"load/{site_id}", f"attachments/{site_id}"):
            told.append(client.get(f"/api/{path}", headers=h))
        told.append(client.post("/api/archive", json=pit("AWAY-2", "Away"), headers=h))
        told.append(client.post(f"/api/attach/{site_id}", headers=h, content_type="multipart/form-data", data={
            "category": "pitwall", "queue_id": str(uuid.uuid4()), "file": (io.BytesIO(b"\xff\xd8\xff"), "wall.jpg")}))
        told.append(client.get("/", headers=h))
    TMP.rename(elsewhere)
    try:
        asking = threading.Thread(target=ask, daemon=True)
        asking.start()
        asking.join(20)
        assert len(told) == 11, f"no answer after {[r.request.path for r in told]}"
        assert told.pop().status_code == 200                # the page itself, with its draft
        assert {(r.status_code, r.get_json()["msg"]) for r in told} == {(503, DISK_AWAY)}, [
            (r.request.path, r.status_code, r.get_json()) for r in told]
        assert not TMP.exists(), sorted(os.listdir(TMP))
    finally:
        if TMP.exists():
            shutil.rmtree(TMP)
        elsewhere.rename(TMP)
    assert "AWAY" in [p["pit_id"] for p in client.get("/api/pits", headers=h).get_json()["pits"]]


def test_previews_and_changes_are_limited_separately():
    # The preview redraws while someone types with the figure in view, so it
    # has its own allowance: using one up must not refuse the other.
    import cryopit.config as config
    with patch.object(config, "RATE_LIMIT_PREVIEWS_PER_MINUTE", 4), \
            patch.object(config, "RATE_LIMIT_WRITES_PER_MINUTE", 2):
        limited = make_app().test_client()
    h = headers("alice-subject", csrf=True)
    previews = [limited.post("/api/profile", json={"meta": {}}, headers=h) for _ in range(5)]
    changes = [limited.post("/api/archive", json={"meta": {}}, headers=h) for _ in range(3)]
    assert [r.status_code == 429 for r in previews] == [False] * 4 + [True], previews
    assert [r.status_code == 429 for r in changes] == [False, False, True], changes
    assert int(previews[-1].headers["Retry-After"]) >= 1


def test_oversized_body_and_internal_errors_are_safe():
    response = client.post("/api/archive", data=b"x" * (4 * 1024 * 1024 + 1),
                           content_type="application/json",
                           headers=headers("alice-subject", csrf=True))
    assert response.status_code == 413

    with patch.object(app.logger, "exception") as expected_log:
        boom = client.get("/api/test-boom", headers=headers("alice-subject"))
    expected_log.assert_called_once()
    text = boom.get_data(as_text=True)
    assert boom.status_code == 500
    assert "/srv/secret" not in text
    assert boom.get_json()["request_id"] == boom.headers["X-Request-ID"]


def test_an_unforeseen_error_says_where_to_look():
    """On a laptop, the window with the error. On a server, a number, and the log has it."""
    import logging
    import cryopit.auth as auth
    import cryopit.repository as repository
    seen, log = io.StringIO(), logging.getLogger("cryopit.repository")
    handler = logging.StreamHandler(seen)
    log.addHandler(handler)
    try:
        with patch.object(repository, "record_revision", side_effect=RuntimeError("unforeseen")):
            lost = client.post("/api/archive", json=pit("LOST-01", "Lost Lake"),
                               headers=headers("alice-subject", csrf=True))
    finally:
        log.removeHandler(handler)
    told = lost.get_json()["msg"]
    number = re.fullmatch(r"Something went wrong, but your work is still here\. "
                          r"To report it, give this number: (\w{8})\.", told)
    assert number and lost.headers["X-Request-ID"].startswith(number[1]), told
    assert f"request_id={number[1]}" in seen.getvalue() and "unforeseen" in seen.getvalue(), seen.getvalue()
    with patch.object(app.logger, "exception"), patch.object(auth, "TRUST_PROXY_AUTH", False):
        told = client.get("/api/test-boom").get_json()["msg"]
    assert told == "Something went wrong. To report it, copy the error from CryoPit's small window."
    for f in (ROOT / "cryopit").rglob("*"):
        if f.suffix in (".py", ".js", ".html"):
            assert not re.search(r"contacting support|review the server log", f.read_text(encoding="utf-8")), f


TESTS = [v for k, v in list(globals().items()) if k.startswith("test_")]
if __name__ == "__main__":
    failures = 0
    for test in TESTS:
        try:
            test()
            print("PASS", test.__name__)
        except Exception as exc:
            failures += 1
            print("FAIL", test.__name__, repr(exc))
    if failures:
        raise SystemExit(f"{failures} Flask security tests failed")
    print(f"{len(TESTS)} Flask security tests passed")
