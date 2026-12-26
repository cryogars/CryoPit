"""Owner-scoped workspace summary and assembled-page tests."""
from __future__ import annotations

import importlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="cryopit-workspace-"))
os.environ["CRYOPIT_DATA_DIR"] = str(TMP)
DB_FILE = str(TMP / "cryopit.db")
EXPORTS_DIR = str(TMP / "exports")
os.environ["CRYOPIT_ENABLE_EDIT"] = "true"

PKG = "_cryopit_workspace_test"
pkg = types.ModuleType(PKG)
pkg.__path__ = [str(ROOT / "cryopit")]
pkg.__version__ = "test"   # what the package root gives its modules
sys.modules[PKG] = pkg


class _Blueprint:
    def __init__(self, *_a, **_k):
        pass

    @staticmethod
    def _decorator(*_a, **_k):
        return lambda fn: fn

    get = post = before_app_request = after_request = _decorator


request = types.SimpleNamespace(args={}, headers={}, path="/api/workspace", method="GET")
flask_stub = types.ModuleType("flask")
flask_stub.Blueprint = _Blueprint
flask_stub.Response = lambda body=None, **kwargs: (body, kwargs)
flask_stub.abort = lambda code, description=None: (_ for _ in ()).throw(RuntimeError(f"{code}: {description}"))
flask_stub.jsonify = lambda obj=None, **kwargs: obj if obj is not None else kwargs
flask_stub.request = request
flask_stub.send_file = lambda path, **kwargs: (path, kwargs)
flask_stub.has_request_context = lambda: False
sys.modules["flask"] = flask_stub

db = importlib.import_module(f"{PKG}.db")
repository = importlib.import_module(f"{PKG}.repository")
web = importlib.import_module(f"{PKG}.web")

CURRENT_OWNER = "alice"
repository.current_user = lambda: CURRENT_OWNER


def reset():
    global CURRENT_OWNER
    CURRENT_OWNER = "alice"
    path = Path(DB_FILE)
    if path.exists():
        path.unlink()
    shutil.rmtree(TMP / "exports", ignore_errors=True)
    db.init_db()
    conn = sqlite3.connect(path)
    try:
        conn.execute("INSERT OR IGNORE INTO campaigns(name) VALUES('WY2026')")
        campaign_id = conn.execute("SELECT campaign_id FROM campaigns WHERE name='WY2026'").fetchone()[0]

        def add_site(site_id, pit_id, owner, updated, pending=None, date="2026-01-20"):
            conn.execute(
                """INSERT INTO sites(site_id,pit_id,owner,campaign_id,date,site,location,
                                     recorded_by,surveyors,export_folder,pending_export_folder,
                                     created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (site_id, pit_id, owner, campaign_id, date, "Upper Ridge",
                 "Grand Mesa", "Recorder", "Observer",
                 None if pending else f"WY2026_{pit_id}_20260120", pending, updated, updated),
            )

        add_site("a-new", "ALICE-NEW", "alice", "2026-03-03 12:00:00", date="2025-12-01")
        add_site("a-old", "ALICE-OLD", "alice", "2026-02-01 12:00:00", date="2026-02-01")
        add_site("a-recover", "ALICE-RECOVER", "alice", "2026-03-02 12:00:00",
                 pending="WY2026_ALICE-RECOVER_20260120")
        add_site("b-private", "BOB-PRIVATE", "bob", "2026-04-01 12:00:00")

        conn.execute(
            """INSERT INTO attachment_uploads(queue_id,site_id,status,category,
                                               original_filename,created_at,updated_at)
               VALUES('11111111-1111-4111-8111-111111111111','a-new','pending',
                      'pitwall','alice.jpg',datetime('now'),datetime('now'))"""
        )
        conn.execute(
            """INSERT INTO attachment_uploads(queue_id,site_id,status,category,
                                               original_filename,created_at,updated_at)
               VALUES('22222222-2222-4222-8222-222222222222','b-private','pending',
                      'pitwall','bob.jpg',datetime('now'),datetime('now'))"""
        )
        conn.execute(
            """INSERT INTO attachments(site_id,category,filename,sha256,storage_status,pending_delete)
               VALUES('a-old','pitwall','missing.jpg',?,'missing',0)""",
            ("a" * 64,),
        )
        conn.execute(
            """INSERT INTO attachments(site_id,category,filename,sha256,storage_status,pending_delete)
               VALUES('b-private','pitwall','private-missing.jpg',?,'missing',0)""",
            ("b" * 64,),
        )
        conn.commit()
    finally:
        conn.close()


def test_workspace_summary_is_owner_scoped():
    reset()
    summary = repository.workspace_summary()
    assert [p["pit_id"] for p in summary["recovery"]] == ["ALICE-RECOVER"]
    assert summary["recovery"][0]["site"] == "Upper Ridge"
    assert summary["missing_attachments"] == 1
    assert "BOB-PRIVATE" not in repr(summary)


def test_workspace_api_uses_authenticated_identity_only():
    reset()
    request.args = {"owner": "bob"}
    response = web.api_workspace()
    assert [p["pit_id"] for p in response["recovery"]] == ["ALICE-RECOVER"]
    assert response["missing_attachments"] == 1
    assert "owner" not in response
    assert "BOB-PRIVATE" not in repr(response)


def test_workspace_page_is_the_initial_operational_view():
    reset()
    html = web._render_form()
    assert 'id="workspace"' in html
    assert 'id="workspace-new"' in html
    assert '<h1 id="workspace-title">Pits</h1>' in html
    # Home is the list: one search field, no separate way to find a pit.
    assert html.count('type="search"') == 1 and 'id="lib-q"' in html
    assert 'id="lib-list"' in html
    for gone in ('workspace-find', 'Edit existing pit', 'workspace-recent', 'Recent pits'):
        assert gone not in html, gone
    assert 'id="workspace-current"' in html
    assert 'id="workspace-recovery"' in html
    assert 'id="workspace-photo-summary"' in html
    assert 'id="app-shell" hidden' in html
    assert 'initWorkspace();' in html
    # The sign-in note is only true behind institutional sign-in.
    assert 'Hosted CryoPit is designed to use your institution’s SSO identity' not in html
    assert '__SSO_SCOPE_NOTE__' not in html
    saved = web.TRUST_PROXY_AUTH
    try:
        web.TRUST_PROXY_AUTH = True
        web._page_cache["stamp"] = None
        assert 'Hosted CryoPit is designed to use your institution’s SSO identity' in web._render_form()
    finally:
        web.TRUST_PROXY_AUTH = saved
        web._page_cache["stamp"] = None
    assert 'Designed by the <a href="https://www.cryogars.com/"' in html


def test_workspace_endpoint_does_not_expose_browser_local_photo_bytes():
    reset()
    response = web.api_workspace()
    assert set(response) == {"recovery", "missing_attachments", "deleted"}
    assert "file" not in repr(response).lower()
    assert "blob" not in repr(response).lower()


def test_workspace_listing_is_empty_when_saved_record_access_is_disabled():
    reset()
    original = web.ENABLE_EDIT
    try:
        web.ENABLE_EDIT = False
        response = web.api_workspace()
        assert response == {"recovery": [], "missing_attachments": 0, "deleted": 0}
        request.args = {}
        assert web.api_pits()["pits"] == []
    finally:
        web.ENABLE_EDIT = original


def test_known_locations_are_the_owners_archived_ones():
    """§1's list of earlier Locations: the owner's, once each, with where those
    pits were; a pit still being recovered, and other people's, are left out."""
    reset()
    with sqlite3.connect(DB_FILE) as conn:
        conn.execute("UPDATE sites SET latitude=39.03, longitude=-108.06 WHERE site_id='a-new'")
        conn.execute("UPDATE sites SET location='Togwotee Pass, WY' WHERE site_id='a-old'")
        conn.execute("UPDATE sites SET location='Not yet archived' WHERE site_id='a-recover'")
        conn.execute("UPDATE sites SET location='Bob only' WHERE site_id='b-private'")
    assert web.api_earlier()["locations"] == [
        {"name": "Grand Mesa", "lat": 39.03, "lon": -108.06},
        {"name": "Togwotee Pass, WY", "lat": None, "lon": None}]
    original = web.ENABLE_EDIT
    try:
        web.ENABLE_EDIT = False
        assert web.api_earlier() == {"locations": [], "last": None}
    finally:
        web.ENABLE_EDIT = original


def test_a_location_spelled_twice_is_one_and_the_last_pit_lends_its_crew():
    reset()
    pit = {"meta": {"site": "Upper Ridge", "date": "2026-02-01", "recorded_by": "Ana", "surveyors": "Ana, Ben",
                    "gps_device": "Garmin 66i", "gps_uncertainty": 5, "comments": "not carried over"},
           "instruments": [{"name": "SMP", "sn": "19", "used": "Y"}, {"name": "Lyte Probe", "sn": "", "used": "N"}]}
    with sqlite3.connect(DB_FILE) as conn:
        conn.execute("UPDATE sites SET location='grand  mesa', raw_json=? WHERE site_id='a-old'", (json.dumps(pit),))
        conn.execute("UPDATE sites SET created_at='2026-09-09 00:00:00' WHERE site_id='a-old'")
    got = web.api_earlier()
    assert [l["name"] for l in got["locations"]] == ["grand  mesa"], got["locations"]
    assert got["last"] == {"site": "Upper Ridge", "date": "2026-02-01", "recorded_by": "Ana", "surveyors": "Ana, Ben",
                           "gps_device": "Garmin 66i", "gps_uncertainty": 5,
                           "gps_uncertainty_unit": "m", "lwc_instrument": "", "lwc_device_sn": "",
                           "instruments": [{"name": "SMP", "sn": "19"}]}, got["last"]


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
        raise SystemExit(f"{failures} workspace tests failed")
    print(f"{len(TESTS)} workspace tests passed")
