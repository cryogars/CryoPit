"""Home's pit list: owner-scoped search and paging, campaign by campaign."""
from __future__ import annotations

import importlib
import os
import shutil
import sqlite3
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="cryopit-pit-search-"))
os.environ["CRYOPIT_DATA_DIR"] = str(TMP)
DB_FILE = str(TMP / "cryopit.db")
EXPORTS_DIR = str(TMP / "exports")

PKG = "_cryopit_pit_search_test"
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

    get = post = before_app_request = _decorator


class _Abort(RuntimeError):
    pass


def _abort(code, description=None):
    raise _Abort(f"{code}: {description}")


request = types.SimpleNamespace(args={}, headers={}, path="/api/pits", method="GET")
flask_stub = types.ModuleType("flask")
flask_stub.Blueprint = _Blueprint
flask_stub.Response = lambda body=None, **kwargs: (body, kwargs)
flask_stub.abort = _abort
flask_stub.jsonify = lambda obj=None, **kwargs: obj if obj is not None else kwargs
flask_stub.request = request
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
    db_path = Path(DB_FILE)
    if db_path.exists():
        db_path.unlink()
    if TMP.joinpath("exports").exists():
        shutil.rmtree(TMP / "exports")
    db.init_db()
    conn = sqlite3.connect(db_path)
    try:
        conn.executemany("INSERT OR IGNORE INTO campaigns(name) VALUES(?)",
                         [("WY2026",), ("WY2027",), ("SECRET",)])
        campaigns = dict(conn.execute("SELECT name,campaign_id FROM campaigns"))

        def site(sid, pit_id, owner, campaign, date, place, location, updated,
                 recorder="Recorder", surveyors="Surveyor", pending=None):
            conn.execute(
                """INSERT INTO sites(site_id,pit_id,owner,campaign_id,date,site,location,
                                     recorded_by,surveyors,export_folder,
                                     pending_export_folder,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (sid, pit_id, owner, campaigns[campaign], date, place, location,
                 recorder, surveyors, None if pending else f"{campaign}_{pit_id}_{date}",
                 pending, updated, updated))

        site("a-1", "ALPHA-01", "alice", "WY2026", "2026-01-10", "Upper Ridge",
             "Grand Mesa", "2026-03-01 10:00:00", "Jane Recorder", "Ben Crew")
        site("a-2", "BRAVO-02", "alice", "WY2027", "2027-02-11", "Lower Basin",
             "Mores Creek", "2027-02-12 09:00:00", "Nora Notes", "Jane Smith")
        site("a-3", "CHARLIE-03", "alice", "WY2026", "2026-02-15", "Upper Ridge",
             "Grand Mesa", "2026-02-16 08:00:00")
        site("a-4", "PIT%20", "alice", "WY2026", "2026-02-20", "Percent Site",
             "Grand Mesa", "2026-02-21 08:00:00")
        site("a-pending", "RECOVER-01", "alice", "WY2026", "2026-03-01", "Upper Ridge",
             "Grand Mesa", "2026-03-02 08:00:00", pending="WY2026_RECOVER-01_20260301")
        site("b-1", "BOB-PRIVATE", "bob", "SECRET", "2028-01-01", "Upper Ridge",
             "Secret Place", "2028-01-02 08:00:00", "Jane Smith", "Ben Crew")

        conn.execute("INSERT INTO observers(name) VALUES('Dr Observer')")
        observer_id = conn.execute(
            "SELECT observer_id FROM observers WHERE name='Dr Observer'").fetchone()[0]
        conn.execute("INSERT INTO site_observers(site_id,observer_id,role) VALUES(?,?,?)",
                     ("a-3", observer_id, "surveyor"))

        conn.execute(
            """INSERT INTO attachment_uploads(queue_id,site_id,status,category,
                                               original_filename,created_at,updated_at)
               VALUES('11111111-1111-4111-8111-111111111111','a-1','pending',
                      'pitwall','pending.jpg',datetime('now'),datetime('now'))""")
        conn.execute(
            """INSERT INTO attachments(site_id,category,filename,sha256,storage_status,pending_delete)
               VALUES('a-1','pitwall','stored.jpg',?, 'stored',0)""", ("a" * 64,))
        conn.execute(
            """INSERT INTO attachments(site_id,category,filename,sha256,storage_status,pending_delete)
               VALUES('a-1','pitwall','missing.jpg',?, 'missing',0)""", ("b" * 64,))
        conn.execute(
            """INSERT INTO attachments(site_id,category,filename,sha256,storage_status,pending_delete)
               VALUES('a-1','pitwall','deleting.jpg',?, 'delete_pending',1)""", ("c" * 64,))
        conn.commit()
    finally:
        conn.close()


def test_owner_scope_and_recovery_separation():
    reset()
    result = repository.search_pits(limit=50)
    assert result["total"] == 4
    assert [p["pit_id"] for p in result["pits"]] == [
        "BRAVO-02", "PIT%20", "CHARLIE-03", "ALPHA-01"]
    assert {p["site_id"] for p in result["pits"]} == {"a-1", "a-2", "a-3", "a-4"}
    assert all(p["pit_id"] != "BOB-PRIVATE" for p in result["pits"])
    pending = repository.list_pending_pits()
    assert [p["site_id"] for p in pending] == ["a-pending"]
    # Needs attention names an interrupted pit as the list does.
    assert (pending[0]["site"], pending[0]["location"], pending[0]["date"]) == (
        "Upper Ridge", "Grand Mesa", "2026-03-01")


def test_searches_pit_site_campaign_date_and_observer():
    reset()
    assert [p["site_id"] for p in repository.search_pits(query="alpha")["pits"]] == ["a-1"]
    assert {p["site_id"] for p in repository.search_pits(query="upper ridge")["pits"]} == {"a-1", "a-3"}
    assert [p["site_id"] for p in repository.search_pits(query="WY2027")["pits"]] == ["a-2"]
    assert [p["site_id"] for p in repository.search_pits(query="2026-01-10")["pits"]] == ["a-1"]
    assert [p["site_id"] for p in repository.search_pits(query="Jane Smith")["pits"]] == ["a-2"]
    assert [p["site_id"] for p in repository.search_pits(query="Dr Observer")["pits"]] == ["a-3"]
    assert [p["site_id"] for p in repository.search_pits(query="%")["pits"]] == ["a-4"]


def test_each_word_of_a_search_matches_on_its_own():
    """Words from different fields find a pit, in any order; all must match."""
    reset()
    find = lambda q: [p["site_id"] for p in repository.search_pits(query=q)["pits"]]
    assert find("ridge 2026-01") == find("2026-01 ridge") == ["a-1"]
    assert find("ridge alpha") == ["a-1"]
    assert find("ridge nowhere") == []


def test_search_ignores_case_in_every_alphabet():
    """SQLite folds only A-Z, so accented names missed in the other case."""
    reset()
    conn = sqlite3.connect(DB_FILE)
    try:
        cid = conn.execute("SELECT campaign_id FROM campaigns WHERE name='WY2026'").fetchone()[0]
        conn.execute(
            """INSERT INTO sites(site_id,pit_id,owner,campaign_id,date,site,location,
                                 recorded_by,surveyors,export_folder,created_at,updated_at)
               VALUES('a-acc','DELTA-04','alice',?,'2026-02-22','CAÑÓN Alto','Grand Mesa',
                      'Émilie Lefèvre',?, 'WY2026_DELTA-04_20260222',
                      '2026-02-23 08:00:00','2026-02-23 08:00:00')""",
            (cid, "Jose\u0301 Peña"))          # accent stored as a combining mark
        conn.commit()
    finally:
        conn.close()
    for q in ("émilie", "ÉMILIE", "lefÈvre", "cañón", "Cañón alto", "JOSÉ", "josé peña"):
        found = [p["site_id"] for p in repository.search_pits(query=q)["pits"]]
        assert found == ["a-acc"], (q, found)
    # plain ASCII search behaves as before
    assert [p["site_id"] for p in repository.search_pits(query="ALPHA")["pits"]] == ["a-1"]


def test_pages_are_stable_and_newest_first():
    reset()
    page1 = repository.search_pits(limit=2, offset=0)
    page2 = repository.search_pits(limit=2, offset=2)
    assert page1["total"] == page2["total"] == 4
    assert page1["has_more"] is True and page2["has_more"] is False
    assert [p["pit_id"] for p in page1["pits"] + page2["pits"]] == [
        "BRAVO-02", "PIT%20", "CHARLIE-03", "ALPHA-01"]
    past_end = repository.search_pits(limit=2, offset=10)
    assert past_end["pits"] == [] and past_end["has_more"] is False
    assert repository.search_pits(limit=500)["limit"] == repository.PIT_PAGE == 50


def test_a_campaign_s_pits_come_together():
    """Home groups by campaign, so one dug among another's dates must not split
    it, nor a page end; the campaign with the newest pit comes first."""
    reset()
    conn = sqlite3.connect(DB_FILE)
    try:
        # A campaign typed over the default: CHARLIE is dug between two WY2026 pits.
        conn.execute("INSERT INTO campaigns(name) VALUES('SnowEx')")
        conn.execute("""UPDATE sites SET campaign_id=(SELECT campaign_id FROM campaigns WHERE name='SnowEx')
                        WHERE site_id='a-3'""")
        conn.commit()
    finally:
        conn.close()
    want = [("BRAVO-02", "WY2027"), ("PIT%20", "WY2026"), ("ALPHA-01", "WY2026"), ("CHARLIE-03", "SnowEx")]
    got = [(p["pit_id"], p["campaign"]) for p in repository.search_pits()["pits"]]
    assert got == want, got
    paged = [repository.search_pits(limit=1, offset=i)["pits"][0]["pit_id"] for i in range(4)]
    assert paged == [pit_id for pit_id, _ in want], paged
    # Bob's newer pits and the pits a search leaves out do not order Alice's.
    found = [p["pit_id"] for p in repository.search_pits(query="upper ridge")["pits"]]
    assert found == ["CHARLIE-03", "ALPHA-01"], found


def test_status_counts():
    reset()
    alpha = repository.search_pits(query="ALPHA")["pits"][0]
    assert alpha["pending_photos"] == 1
    assert alpha["attachment_count"] == 2
    assert alpha["missing_attachments"] == 1


def test_a_row_carries_its_snow():
    """The layers, and the SWE the pit's density CSV reports, for Home's rows."""
    reset()
    bare = repository.search_pits(query="ALPHA")["pits"][0]
    assert bare["layers"] == [] and bare["swe"] is None, bare
    conn = sqlite3.connect(DB_FILE)
    with conn:
        conn.execute("UPDATE sites SET total_depth_cm=100 WHERE pit_id='ALPHA-01'")
        site = conn.execute("SELECT site_id FROM sites WHERE pit_id='ALPHA-01'").fetchone()[0]
        for kind, top, bottom, a, grain in (("stratigraphy", 100, 60, None, "PP"), ("stratigraphy", 60, 0, None, "DH"),
                                            ("density", 100, 50, 200, None), ("density", 50, 0, 300, None)):
            conn.execute("INSERT INTO layers(site_id,kind,top_cm,bottom_cm,value_a,grain_type) VALUES(?,?,?,?,?,?)",
                         (site, kind, top, bottom, a, grain))
    conn.close()
    row = repository.search_pits(query="ALPHA")["pits"][0]
    assert row["layers"] == [[100, 60, "PP"], [60, 0, "DH"]] and row["total_depth"] == 100, row
    assert abs(row["swe"] - 250) < 0.5, row["swe"]          # 0.5 m at 200 and 0.5 m at 300 kg/m3
    others = [p for p in repository.search_pits()["pits"] if p["pit_id"] != "ALPHA-01"]
    assert all(p["layers"] == [] for p in others)


def test_api_lists_newest_observation_first():
    reset()
    request.args = {}
    response = web.api_pits()
    assert [p["pit_id"] for p in response["pits"]] == [
        "BRAVO-02", "PIT%20", "CHARLIE-03", "ALPHA-01"]
    assert response["limit"] == 50


def test_api_searches_and_pages_without_accepting_an_owner():
    reset()
    request.args = {"q": "Upper Ridge", "limit": "1", "offset": "0", "owner": "bob"}
    response = web.api_pits()
    assert response["total"] == 2 and len(response["pits"]) == 1
    assert response["pits"][0]["site_id"] == "a-3"
    assert response["has_more"] is True
    assert set(response) == {"pits", "total", "limit", "offset", "has_more"}


def test_api_rejects_bad_paging():
    reset()
    for args in ({"limit": "ten"}, {"offset": "-1"}):
        request.args = args
        try:
            web.api_pits()
        except _Abort as exc:
            assert str(exc).startswith("400:"), exc
        else:
            raise AssertionError(f"{args} was accepted")


def test_assembled_page_has_one_search_on_home():
    html = web._render_form()
    assert 'id="lib-q"' in html and 'role="search"' in html and 'id="lib-list"' in html
    assert "saved-pits" not in html and "loadSavedPits" not in html
    # The sidebar lists only the open pit's sections.
    nav = html[html.index('id="section-index"'):]
    nav = nav[:nav.index("</nav>")]
    assert "search" not in nav.lower()


def test_list_indexes():
    reset()
    conn = sqlite3.connect(DB_FILE)
    try:
        names = {row[1] for row in conn.execute("PRAGMA index_list('sites')")}
        assert {"idx_sites_owner_date", "idx_sites_pending"} <= names
        # Only the removed sort and filter options used these.
        assert not {"idx_sites_owner_updated", "idx_sites_owner_pit_search",
                    "idx_sites_owner_site_search", "idx_sites_owner_campaign_date"} & names
        attachment_names = {row[1] for row in conn.execute("PRAGMA index_list('attachments')")}
        assert "idx_attachments_site_storage" in attachment_names
    finally:
        conn.close()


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
        raise SystemExit(f"{failures} pit search tests failed")
    print(f"{len(TESTS)} pit search tests passed")
