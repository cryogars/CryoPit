"""A pit's own file: made from one CryoPit, added to another (transfer.py).

Dependency-independent: Flask is stubbed because these tests exercise the
storage/repository layer and CLI bundle protocol rather than HTTP routing.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import types
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="cryopit-transfer-"))

if "flask" not in sys.modules:
    flask_stub = types.ModuleType("flask")
    flask_stub.request = types.SimpleNamespace(headers={})
    flask_stub.has_request_context = lambda: False
    sys.modules["flask"] = flask_stub


def load_instance(name, data_dir):
    os.environ["CRYOPIT_DATA_DIR"] = str(data_dir)
    pkg = types.ModuleType(name)
    pkg.__path__ = [str(ROOT / "cryopit")]
    pkg.__version__ = "test"
    sys.modules[name] = pkg
    return types.SimpleNamespace(**{
        mod: importlib.import_module(f"{name}.{mod}")
        for mod in ("db", "repository", "archive_lifecycle", "attachment_storage",
                    "revisions", "transfer")
    })


SRC_DB = TMP / "source" / "cryopit.db"
SRC_EXPORTS = TMP / "source" / "exports"
SRC = load_instance("_cryopit_transfer_source", TMP / "source")
in_maintenance = importlib.import_module("_cryopit_transfer_source.storage_lifecycle").in_maintenance


def payload(pid="FIELD-1", density=250, date="2026-02-10"):
    return {
        "meta": {
            "pit_id": pid, "campaign": "WY2026", "date": date,
            "location": "Grand Mesa", "site": "Upper Ridge",
            "total_depth": 100, "recorded_by": "Field Scientist",
            "surveyors": "Crew Member", "no_instruments": False,
            "no_tasks": False, "density_resolution_method": "interval_precedence",
        },
        "weather": {}, "ground": {}, "temperature": [],
        "density": [{"top": 100, "bottom": 0, "a": density,
                     "b": density + 5, "c": None}],
        "lwc": [], "stratigraphy": [], "ssa": [],
        "ssa_calibration": {}, "instruments": [], "attachment_manifest": [],
    }


def render_ok(_payload):
    return b"\x89PNG\r\n\x1a\nTRANSFER", b"%PDF-1.4\nTRANSFER"


def reset_source():
    for path in (SRC_DB, SRC_EXPORTS):
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    SRC.db.init_db()


def new_destination(label="dest"):
    db = TMP / f"{label}.db"
    exports = TMP / f"{label}-exports"
    for path in (db, exports):
        if path.is_dir(): shutil.rmtree(path)
        elif path.exists(): path.unlink()
    return db, exports


def archive_source(p=None, site_id=None):
    result = SRC.archive_lifecycle.archive_payload(p or payload(), site_id, render_ok)
    assert result["ok"], result
    return result


def add_source_attachment(site_id, data=b"field photo", *, pending=False,
                          category="pitwall", top_cm=None, bottom_cm=None):
    digest = hashlib.sha256(data).hexdigest()
    qid = str(uuid.uuid4())
    conn = sqlite3.connect(SRC_DB)
    try:
        folder = conn.execute("SELECT export_folder FROM sites WHERE site_id=?",
                              (site_id,)).fetchone()[0]
        filename = "wall.jpg"
        rel = SRC.attachment_storage.target_relpath(category, top_cm, bottom_cm, filename)
        path = SRC_EXPORTS / folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        att_id = conn.execute(
            """INSERT INTO attachments
               (site_id,category,filename,sha256,top_cm,bottom_cm,storage_status,pending_delete)
               VALUES (?,?,?,?,?,?, 'stored',0)""",
            (site_id, category, filename, digest, top_cm, bottom_cm),
        ).lastrowid
        conn.execute(
            """INSERT INTO attachment_uploads
               (queue_id,site_id,category,original_filename,mime_type,size_bytes,
                client_sha256,top_cm,bottom_cm,status,attachment_id)
               VALUES (?,?,?,?,'image/jpeg',?,?,?,?, 'stored',?)""",
            (qid, site_id, category, filename, len(data), digest, top_cm, bottom_cm, att_id),
        )
        pending_qid = None
        if pending:
            pending_qid = str(uuid.uuid4())
            conn.execute(
                """INSERT INTO attachment_uploads
                   (queue_id,site_id,category,original_filename,mime_type,size_bytes,
                    client_sha256,status)
                   VALUES (?,?,'pitwall','later.jpg','image/jpeg',10,?,'pending')""",
                (pending_qid, site_id, "0" * 64),
            )
        conn.commit()
        return qid, pending_qid, digest
    finally:
        conn.close()


def only_pit(db=SRC_DB):
    with contextlib.closing(sqlite3.connect(db)) as conn:
        [[site_id]] = conn.execute("SELECT site_id FROM sites").fetchall()
    return site_id


def bundle_for(path, site_id=None):
    return SRC.transfer.create_transfer(path, site_id or only_pit(), db_path=SRC_DB,
                                        export_dir=SRC_EXPORTS, owner="local")


def rewrite_bundle_record(source, target, mutate):
    """The same pit's file with its record changed."""
    with zipfile.ZipFile(source) as src:
        contents = {info.filename: src.read(info.filename) for info in src.infolist()}
    record = json.loads(contents["cryopit.json"])
    mutate(record)
    contents["cryopit.json"] = json.dumps(record).encode()
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for name, data in contents.items():
            dst.writestr(name, data)


def refused(bundle):
    try:
        SRC.transfer.verify_transfer(bundle)
    except SRC.transfer.TransferError as exc:
        return str(exc)
    raise AssertionError(f"{bundle} was let through")


def central_edit(db_path, site_id, new_payload, owner="alice"):
    conn = SRC.db.get_conn(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        camp = new_payload["meta"]["campaign"]
        conn.execute("INSERT OR IGNORE INTO campaigns(name) VALUES(?)", (camp,))
        campaign_id = conn.execute("SELECT campaign_id FROM campaigns WHERE name=?",
                                   (camp,)).fetchone()[0]
        raw = SRC.revisions.canonical_json(new_payload)
        values = SRC.repository._site_values(new_payload, owner, raw, campaign_id)
        assignments = ",".join(f'"{k}"=?' for k in values)
        conn.execute(f"UPDATE sites SET {assignments},updated_at=datetime('now') WHERE site_id=?",
                     [*values.values(), site_id])
        for table in ("site_observers", "site_instruments", "layers",
                      "ssa_calibration", "swe_samples"):
            conn.execute(f"DELETE FROM {table} WHERE site_id=?", (site_id,))
        SRC.repository._write_children(conn, new_payload, site_id)
        revision = SRC.revisions.record_revision(conn, site_id, owner, new_payload)
        conn.execute("COMMIT")
        return revision
    finally:
        conn.close()


def test_first_archive_records_installation_and_revision_identity():
    reset_source()
    first = archive_source()
    conn = sqlite3.connect(SRC_DB)
    try:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(sites)")}
        assert "current_revision_id" in columns
        installation = conn.execute(
            "SELECT value FROM app_metadata WHERE key='installation_id'"
        ).fetchone()[0]
        uuid.UUID(installation)
        row = conn.execute(
            """SELECT s.current_revision_id,r.revision_number,r.parent_revision_id,
                      r.record_hash,r.source_installation_id
                 FROM sites s JOIN site_revisions r
                   ON r.revision_id=s.current_revision_id
                WHERE s.site_id=?""", (first["site_id"],)
        ).fetchone()
        assert row[0] == first["revision_id"] and row[1] == 1 and row[2] is None
        assert row[4] == installation
    finally:
        conn.close()



def test_a_new_database_has_its_installation_id_from_the_start():
    reset_source()
    def installation():
        conn = sqlite3.connect(SRC_DB)
        try:
            return conn.execute(
                "SELECT value FROM app_metadata WHERE key='installation_id'").fetchone()[0]
        finally:
            conn.close()
    first = installation()   # before any pit was archived
    uuid.UUID(first)
    SRC.db.init_db()
    assert installation() == first


def test_rearchive_creates_revision_only_when_payload_changes():
    reset_source()
    first = archive_source()
    same = archive_source(payload(), first["site_id"])
    assert same["revision_created"] is False and same["revision_number"] == 1
    changed = archive_source(payload(density=300), first["site_id"])
    assert changed["revision_created"] is True and changed["revision_number"] == 2
    conn = sqlite3.connect(SRC_DB)
    try:
        rows = conn.execute(
            "SELECT revision_id,parent_revision_id,revision_number FROM site_revisions ORDER BY revision_number"
        ).fetchall()
        assert len(rows) == 2 and rows[1][1] == rows[0][0]
    finally:
        conn.close()


def test_new_import_is_owner_mapped_idempotent_and_audited():
    reset_source(); first = archive_source()
    bundle = TMP / "new.zip"; manifest = bundle_for(bundle)
    assert not in_maintenance(SRC_EXPORTS)
    dst_db, dst_exports = new_destination("new")
    dry = SRC.transfer.import_transfer(
        bundle, destination_owner="alice-subject", db_path=dst_db,
        export_dir=dst_exports, dry_run=True)
    assert dry["summary"] == {"new": 1}
    assert not dst_db.exists() and not dst_exports.exists()
    report = SRC.transfer.import_transfer(
        bundle, destination_owner="alice-subject", db_path=dst_db,
        export_dir=dst_exports)
    assert report["summary"] == {"imported": 1}
    assert not in_maintenance(dst_exports)
    repeat = SRC.transfer.import_transfer(
        bundle, destination_owner="alice-subject", db_path=dst_db,
        export_dir=dst_exports)
    assert repeat["summary"] == {"already": 1}
    conn = sqlite3.connect(dst_db)
    try:
        site = conn.execute(
            "SELECT owner,current_revision_id,export_folder,pending_export_folder FROM sites"
        ).fetchone()
        assert site[0] == "alice-subject" and site[1] == first["revision_id"]
        assert site[2] and site[3] is None
        revision = conn.execute(
            "SELECT source_owner,source_installation_id,import_bundle_id FROM site_revisions"
        ).fetchone()
        assert revision[0] == "local" and revision[1] == manifest["source_installation_id"]
        assert revision[2] == manifest["bundle_id"]
        audit = conn.execute(
            "SELECT status,summary_json FROM transfer_imports"
        ).fetchone()
        assert audit[0] == "complete" and json.loads(audit[1]) == {"already": 1}
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()


def test_density_resolution_method_survives_field_transfer():
    reset_source()
    p = payload("DENSITY-METHOD")
    p["meta"]["density_resolution_method"] = "depth_grid_averaging"
    first = archive_source(p)
    bundle = TMP / "density-method.zip"
    bundle_for(bundle)
    dst_db, dst_exports = new_destination("density-method")
    result = SRC.transfer.import_transfer(
        bundle, destination_owner="alice", db_path=dst_db, export_dir=dst_exports)
    assert result["summary"] == {"imported": 1}
    conn = sqlite3.connect(dst_db)
    try:
        method, raw, current_revision = conn.execute(
            "SELECT density_resolution_method,raw_json,current_revision_id "
            "FROM sites WHERE site_id=?", (first["site_id"],)).fetchone()
        assert method == "depth_grid_averaging"
        assert json.loads(raw)["meta"]["density_resolution_method"] == "depth_grid_averaging"
        revision_raw = conn.execute(
            "SELECT raw_json FROM site_revisions WHERE revision_id=?",
            (current_revision,)).fetchone()[0]
        assert json.loads(revision_raw)["meta"]["density_resolution_method"] == "depth_grid_averaging"
    finally:
        conn.close()



def test_fast_forward_accepts_field_revision_descended_from_central_tip():
    reset_source(); first = archive_source()
    b1 = TMP / "ff1.zip"; bundle_for(b1)
    dst_db, dst_exports = new_destination("ff")
    SRC.transfer.import_transfer(b1, destination_owner="alice", db_path=dst_db,
                                 export_dir=dst_exports)
    changed_payload = payload("FIELD-1-CORRECTED", density=310, date="2026-02-11")
    second = archive_source(changed_payload, first["site_id"])
    b2 = TMP / "ff2.zip"; bundle_for(b2)
    plan = SRC.transfer.inspect_transfer(
        b2, destination_owner="alice", db_path=dst_db, export_dir=dst_exports)
    assert plan["summary"] == {"fast_forward": 1}
    result = SRC.transfer.import_transfer(
        b2, destination_owner="alice", db_path=dst_db, export_dir=dst_exports)
    assert result["summary"] == {"imported": 1}
    conn = sqlite3.connect(dst_db)
    try:
        row = conn.execute(
            "SELECT pit_id,current_revision_id,export_folder FROM sites"
        ).fetchone()
        assert row == ("FIELD-1-CORRECTED", second["revision_id"],
                       "WY2026_FIELD-1-CORRECTED_20260211")
        assert conn.execute("SELECT COUNT(*) FROM site_revisions").fetchone()[0] == 2
        assert conn.execute("SELECT value_a FROM layers WHERE kind='density'").fetchone()[0] == 310
    finally:
        conn.close()
    assert not (dst_exports / "WY2026_FIELD-1_20260210").exists()


def test_a_pit_changed_on_both_sides_waits_for_someone_to_choose():
    reset_source(); first = archive_source()
    b1 = TMP / "div1.zip"; bundle_for(b1)
    dst_db, dst_exports = new_destination("div")
    SRC.transfer.import_transfer(b1, destination_owner="alice", db_path=dst_db,
                                 export_dir=dst_exports)
    central_edit(dst_db, first["site_id"], payload(density=275), "alice")
    archive_source(payload(density=325), first["site_id"])
    b2 = TMP / "div2.zip"; bundle_for(b2)
    plan = SRC.transfer.inspect_transfer(
        b2, destination_owner="alice", db_path=dst_db, export_dir=dst_exports)
    assert plan["summary"] == {"both": 1}
    before = sorted(p.as_posix() for p in dst_exports.rglob("*"))
    result = SRC.transfer.import_transfer(
        b2, destination_owner="alice", db_path=dst_db, export_dir=dst_exports)
    assert result["summary"] == {"both": 1}
    assert before == sorted(p.as_posix() for p in dst_exports.rglob("*")), "it left something behind"
    assert not in_maintenance(dst_exports)
    conn = sqlite3.connect(dst_db)
    try:
        assert conn.execute("SELECT value_a FROM layers WHERE kind='density'").fetchone()[0] == 275
        assert conn.execute("SELECT COUNT(*) FROM transfer_import_items WHERE result='both'").fetchone()[0] == 1
    finally:
        conn.close()


def test_multiple_field_databases_converge_into_one_central_database():
    reset_source(); one = archive_source(payload("LAPTOP-A"))
    b1 = TMP / "multi-a.zip"; bundle_for(b1)

    db2 = TMP / "source2" / "cryopit.db"; exp2 = TMP / "source2" / "exports"
    SRC2 = load_instance("_cryopit_transfer_source2", TMP / "source2")
    SRC2.db.init_db()
    two = SRC2.archive_lifecycle.archive_payload(payload("LAPTOP-B", density=330), None, render_ok)
    assert two["ok"]
    b2 = TMP / "multi-b.zip"
    SRC2.transfer.create_transfer(b2, only_pit(db2), db_path=db2, export_dir=exp2, owner="local")

    dst_db, dst_exports = new_destination("multi")
    SRC.transfer.import_transfer(b1, destination_owner="alice", db_path=dst_db,
                                 export_dir=dst_exports)
    SRC.transfer.import_transfer(b2, destination_owner="alice", db_path=dst_db,
                                 export_dir=dst_exports)
    conn = sqlite3.connect(dst_db)
    try:
        rows = conn.execute("SELECT site_id,pit_id FROM sites ORDER BY pit_id").fetchall()
        assert rows == sorted([(one["site_id"], "LAPTOP-A"),
                               (two["site_id"], "LAPTOP-B")], key=lambda x: x[1])
        installations = {r[0] for r in conn.execute(
            "SELECT DISTINCT source_installation_id FROM site_revisions")}
        assert len(installations) == 2
    finally:
        conn.close()


def test_different_site_with_same_human_pit_id_is_conflict():
    reset_source(); archive_source(payload("COLLIDE"))
    b1 = TMP / "collide-a.zip"; bundle_for(b1)
    dst_db, dst_exports = new_destination("collide")
    SRC.transfer.import_transfer(b1, destination_owner="alice", db_path=dst_db,
                                 export_dir=dst_exports)

    db2 = TMP / "collision-source2" / "cryopit.db"; exp2 = TMP / "collision-source2" / "exports"
    SRC2 = load_instance("_cryopit_transfer_collision2", TMP / "collision-source2")
    SRC2.db.init_db(); second = SRC2.archive_lifecycle.archive_payload(payload("COLLIDE"), None, render_ok)
    assert second["ok"]
    b2 = TMP / "collide-b.zip"
    SRC2.transfer.create_transfer(b2, only_pit(db2), db_path=db2, export_dir=exp2, owner="local")
    plan = SRC.transfer.inspect_transfer(
        b2, destination_owner="alice", db_path=dst_db, export_dir=dst_exports)
    assert plan["summary"] == {"conflict": 1}


def test_a_pit_id_with_a_space_around_it_can_still_be_sent():
    # Archived without its spaces, but recorded with them: every copy of it was
    # refused as changed, in Send and in the backup.
    reset_source(); archived = archive_source(payload(" SPACED "))
    assert archived["ok"], archived
    bundle = TMP / "spaced.zip"; bundle_for(bundle)
    dst_db, dst_exports = new_destination("spaced")
    result = SRC.transfer.import_transfer(
        bundle, destination_owner="alice", db_path=dst_db, export_dir=dst_exports)
    assert result["summary"] == {"imported": 1}, result


def test_attachments_and_pending_expectations_transfer_by_stable_identity():
    reset_source(); first = archive_source()
    stored_qid, pending_qid, digest = add_source_attachment(first["site_id"], pending=True)
    bundle = TMP / "attachments.zip"; bundle_for(bundle)
    dst_db, dst_exports = new_destination("attachments")
    result = SRC.transfer.import_transfer(
        bundle, destination_owner="alice", db_path=dst_db, export_dir=dst_exports)
    assert result["summary"] == {"imported": 1}
    conn = sqlite3.connect(dst_db)
    try:
        site = conn.execute("SELECT export_folder FROM sites").fetchone()[0]
        att = conn.execute(
            "SELECT attachment_id,filename,sha256,storage_status FROM attachments"
        ).fetchone()
        assert att[2:] == (digest, "stored")
        uploads = conn.execute(
            "SELECT queue_id,status,attachment_id FROM attachment_uploads ORDER BY status"
        ).fetchall()
        by_qid = {r[0]: r[1:] for r in uploads}
        assert by_qid[stored_qid] == ("stored", att[0])
        assert by_qid[pending_qid] == ("pending", None)
        assert hashlib.sha256((dst_exports / site / "uploads/pitwall/wall.jpg").read_bytes()).hexdigest() == digest
    finally:
        conn.close()


def test_stratigraphy_photo_transfers_into_its_layer_folder():
    # Bundle verification once checked categories against the per-pit caps,
    # which have no "stratigraphy" entry, so any pit with a layer photo was
    # refused as "invalid attachment metadata".
    reset_source(); first = archive_source()
    _qid, _pending, digest = add_source_attachment(
        first["site_id"], b"layer photo", category="stratigraphy", top_cm=62, bottom_cm=45)
    bundle = TMP / "stratigraphy.zip"; bundle_for(bundle)
    dst_db, dst_exports = new_destination("stratigraphy")
    result = SRC.transfer.import_transfer(
        bundle, destination_owner="alice", db_path=dst_db, export_dir=dst_exports)
    assert result["summary"] == {"imported": 1}, result
    conn = sqlite3.connect(dst_db)
    try:
        site = conn.execute("SELECT export_folder FROM sites").fetchone()[0]
        row = conn.execute("SELECT category,top_cm,bottom_cm,sha256 FROM attachments").fetchone()
    finally:
        conn.close()
    assert row == ("stratigraphy", 62, 45, digest), row
    photo = dst_exports / site / "uploads/stratigraphy/062-045cm/wall.jpg"
    assert hashlib.sha256(photo.read_bytes()).hexdigest() == digest


def test_same_revision_imports_new_and_progressed_photo_queue_state():
    reset_source(); first = archive_source()
    initial = TMP / "queue-state-initial.zip"; bundle_for(initial)
    dst_db, dst_exports = new_destination("queue-state")
    SRC.transfer.import_transfer(initial, destination_owner="alice", db_path=dst_db,
                                 export_dir=dst_exports)

    _stored_qid, pending_qid, _digest = add_source_attachment(first["site_id"], pending=True)
    with_pending = TMP / "queue-state-pending.zip"; bundle_for(with_pending)
    plan = SRC.transfer.inspect_transfer(
        with_pending, destination_owner="alice", db_path=dst_db, export_dir=dst_exports)
    assert plan["summary"] == {"attachments": 1}
    SRC.transfer.import_transfer(with_pending, destination_owner="alice", db_path=dst_db,
                                 export_dir=dst_exports)
    conn = sqlite3.connect(dst_db)
    try:
        assert conn.execute(
            "SELECT status FROM attachment_uploads WHERE queue_id=?", (pending_qid,)
        ).fetchone()[0] == "pending"
    finally:
        conn.close()

    conn = sqlite3.connect(SRC_DB)
    try:
        conn.execute(
            "UPDATE attachment_uploads SET status='cancelled',last_error='cancelled in field' "
            "WHERE queue_id=?", (pending_qid,)
        )
        conn.commit()
    finally:
        conn.close()
    cancelled = TMP / "queue-state-cancelled.zip"; bundle_for(cancelled)
    plan = SRC.transfer.inspect_transfer(
        cancelled, destination_owner="alice", db_path=dst_db, export_dir=dst_exports)
    assert plan["summary"] == {"attachments": 1}
    SRC.transfer.import_transfer(cancelled, destination_owner="alice", db_path=dst_db,
                                 export_dir=dst_exports)
    conn = sqlite3.connect(dst_db)
    try:
        assert conn.execute(
            "SELECT status,last_error FROM attachment_uploads WHERE queue_id=?", (pending_qid,)
        ).fetchone() == ("cancelled", "cancelled in field")
    finally:
        conn.close()

def test_a_pits_file_is_its_folder_and_its_record():
    """Whoever opens it, without CryoPit too, sees what is in exports."""
    reset_source(); first = archive_source()
    add_source_attachment(first["site_id"])
    bundle = TMP / "layout.zip"; record = bundle_for(bundle)
    folder = Path(first["folder"])
    with zipfile.ZipFile(bundle) as zf:
        assert zf.namelist()[0] == "cryopit.json"
        assert {n.split("/")[0] for n in zf.namelist()} == {"cryopit.json", "csv", "figures", "uploads"}
        for name in zf.namelist()[1:]:
            assert zf.read(name) == (folder / name).read_bytes(), name
        assert json.loads(zf.read("cryopit.json")) == record
    assert record["photos_left_out"] == 0 and len(record["attachments"]) == 1
    # without its photographs, for an email: it says so, and it is a whole file too
    small = SRC.transfer.create_transfer(TMP / "small.zip", first["site_id"], db_path=SRC_DB,
                                         export_dir=SRC_EXPORTS, owner="local", photos=False)
    assert small["photos_left_out"] == 1 and small["attachments"] == small["attachment_uploads"] == []
    db, exports = new_destination("small")
    assert _import(TMP / "small.zip", db, exports)["photos_left_out"] == 1
    # they can follow: nothing else changes
    assert _import(bundle, db, exports)["was"] == "attachments"
    assert (exports / folder.name / "uploads/pitwall/wall.jpg").read_bytes() == b"field photo"
    assert _import(TMP / "small.zip", db, exports)["result"] == "already"
    assert (exports / folder.name / "uploads/pitwall/wall.jpg").exists()


def test_corrupt_bundle_is_rejected_before_destination_changes():
    reset_source(); archive_source(); clean = TMP / "clean.zip"; bundle_for(clean)
    corrupt = TMP / "corrupt.zip"
    with zipfile.ZipFile(clean) as src, zipfile.ZipFile(corrupt, "w") as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            dst.writestr(info, data + b" " if "density" in info.filename else data)
    dst_db, dst_exports = new_destination("corrupt")
    try:
        SRC.transfer.import_transfer(corrupt, destination_owner="alice",
                                     db_path=dst_db, export_dir=dst_exports)
    except SRC.transfer.TransferError as exc:
        assert "checksum of csv/" in str(exc) and "Copy it again" in str(exc), exc
    else:
        raise AssertionError("corrupt transfer was accepted")
    assert not dst_db.exists() and not dst_exports.exists()


def test_a_record_that_does_not_agree_with_itself_is_refused():
    reset_source(); first = archive_source()
    add_source_attachment(first["site_id"], category="stratigraphy", top_cm=62, bottom_cm=45, pending=True)
    archive_source(payload(density=300), first["site_id"])
    clean, bad = TMP / "semantic-clean.zip", TMP / "semantic-bad.zip"; bundle_for(clean)
    SRC.transfer.verify_transfer(clean)

    def change(path, value):
        def mutate(record):
            *way, last = path
            for step in way:
                record = record[step]
            record[last] = value(record[last]) if callable(value) else value
        return mutate
    other = str(uuid.uuid4())
    for says, mutate in (
            ("Pit ID", change(["pit_id"], "LOOKALIKE")),
            ("source owner", change(["revisions", -1, "source_owner"], "alice\u200badmin")),
            ("source provenance", change(["source_installation_id"], other.upper())),
            ("folder", change(["export_folder"], "WY2026_OTHER_20260210")),
            ("checksum of version 1", change(["revisions", 0, "payload", "meta", "site"], "Elsewhere")),
            ("version 2 does not follow", change(["revisions", 1, "parent_revision_id"], other)),
            ("version 2 does not follow", change(["revisions", 1, "revision_number"], 7)),
            ("latest version", change(["current_revision_id"], other)),
            ("the place of wall.jpg", change(["attachments", 0, "relpath"], "uploads/pitwall/wall.jpg")),
            ("wall.jpg is not in it", change(["attachment_uploads"], lambda rows: [
                {**row, "attachment_key": None} for row in rows])),
            ("missing or was added", change(["files"], lambda files: files[1:])),
            ("missing or was added", change(["files"], lambda files: files + files[:1])),
            ("not whole", change(["revisions"], [])), ("not whole", change(["files"], 5)),
            ("not whole", change(["attachments", 0, "sha256"], None)),
            ("photograph's record", change(["attachments", 0, "sha256"], "z" * 64)),
            ("photograph's record", change(["attachments", 0, "category"], "selfie")),
            ("photographs of a layer", change(["attachment_uploads"], lambda rows: rows + [
                {**row, "queue_id": str(uuid.uuid4()), "status": "pending"}
                for row in rows if row["category"] == "stratigraphy" for _ in range(20)])),
            ("newer CryoPit", change(["format"], "cryopit-pit-v2")),
            ("newer CryoPit", change(["payload_version"], 2)),
            ("not whole", change(["format"], "something-else"))):
        rewrite_bundle_record(clean, bad, mutate)
        assert says in refused(bad), (says, refused(bad))
    # On Windows Python reads the \ in a ZIP as /, so there it is a file of the csv folder.
    backslash = "missing or was added" if os.sep == "\\" else "a file called"
    for name, data, says in (("uploads/pitwall/extra.jpg", b"x", "missing or was added"),
                             ("../outside.txt", b"x", "a file called"),
                             ("/etc/x", b"x", "a file called"), ("csv\\x.csv", b"x", backslash)):
        shutil.copyfile(clean, bad)
        with zipfile.ZipFile(bad, "a") as zf:
            zf.writestr(name, data)
        assert says in refused(bad), (name, refused(bad))
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("holiday.txt", "x")
    assert refused(bad) == "There are no pits from CryoPit in this ZIP."


def test_a_refused_transfer_says_which_pit_and_what_to_do():
    reset_source(); first = archive_source()
    shutil.rmtree(Path(first["folder"]) / "csv")
    said = io.StringIO()
    with contextlib.redirect_stderr(said):
        code = SRC.transfer.main(["--data-dir", str(Path(SRC.db.DB_PATH).parent), "export",
                                  "--owner", "local", "--output", str(TMP / "no.zip")])
    assert code == 2 and not (TMP / "no.zip").exists()
    assert said.getvalue().strip() == ("NOT DONE: FIELD-1 is missing its CSV files or figures. "
                                       "Open the pit and archive it again."), said.getvalue()
    assert first["site_id"] not in said.getvalue() and "usage:" not in said.getvalue()


def test_a_folder_someone_looked_into_is_still_exportable():
    """Finder, Windows Explorer and Office leave files in a folder they show, and
    people put theirs there; the transfer refused the pit for them. They are not
    the pit's, so they stay where they are and out of the ZIP."""
    reset_source(); first = archive_source()
    folder = Path(first["folder"])
    known = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    others = (".DS_Store", "csv/._data.csv", "uploads/.DS_Store", "uploads/Thumbs.db", "figures/desktop.ini",
              "csv/.~lock.density.csv#", "csv/~$density.xlsx", "uploads/mine.jpg", ".attachment-staging/x")
    for rel in others:
        (folder / rel).parent.mkdir(exist_ok=True)
        (folder / rel).write_bytes(b"someone else's")
    bundle = TMP / "looked-into.zip"
    bundle_for(bundle)
    with zipfile.ZipFile(bundle) as zf:
        inside = sorted(set(zf.namelist()) - {"cryopit.json"})
    assert inside == [n for n in known if not n.startswith(".")], set(inside) ^ set(known)
    assert all((folder / rel).exists() for rel in others)
    # but not while a photo is still on its way in: the database knows
    add_source_attachment(first["site_id"], pending=True)
    conn = sqlite3.connect(SRC.db.DB_PATH)
    with conn:
        conn.execute("UPDATE attachment_uploads SET publication_state='staged',staged_relpath='.attachment-staging/x'")
    conn.close()
    try:
        bundle_for(TMP / "refused.zip")
    except SRC.transfer.TransferError as exc:
        assert "still arriving" in str(exc), exc
    else:
        raise AssertionError("a pit with half a photo was let through")


def test_source_pending_archive_is_not_exportable():
    reset_source()
    with patch.object(__import__("logging").getLogger(SRC.archive_lifecycle.__name__), "exception") as expected_log:
        failed = SRC.archive_lifecycle.archive_payload(
            payload("PENDING"), None,
            lambda _p: (_ for _ in ()).throw(RuntimeError("render failed")),
        )
    expected_log.assert_called_once()
    assert failed["pending"]
    try:
        bundle_for(TMP / "pending.zip")
    except SRC.transfer.TransferError as exc:
        assert str(exc).startswith("PENDING has an archive that was interrupted"), exc
    else:
        raise AssertionError("pending source pit was exported")


def test_resume_repairs_db_committed_before_new_folder_publication():
    reset_source(); first = archive_source(); bundle = TMP / "resume.zip"; bundle_for(bundle)
    dst_db, dst_exports = new_destination("resume")
    record = SRC.transfer.verify_transfer(bundle)["record"]
    SRC.db.init_db(dst_db)
    conn = SRC.db.get_conn(dst_db)
    try:
        conn.execute("BEGIN IMMEDIATE")
        plan = SRC.transfer._prepare_attachment_plan(
            conn, record, dst_exports, None,
            SRC.transfer.derive_export_folder(record["revisions"][-1]["payload"]),
        )
        SRC.transfer._upsert_record(conn, record, "alice", record["export_folder"], record["bundle_id"])
        SRC.transfer._upsert_attachments(conn, record, plan)
        conn.execute("COMMIT")
    finally:
        conn.close()
    inspect = SRC.transfer.inspect_transfer(
        bundle, destination_owner="alice", db_path=dst_db, export_dir=dst_exports)
    assert inspect["summary"] == {"resume": 1}
    result = SRC.transfer.import_transfer(
        bundle, destination_owner="alice", db_path=dst_db, export_dir=dst_exports)
    assert result["summary"] == {"imported": 1}
    conn = sqlite3.connect(dst_db)
    try:
        assert conn.execute(
            "SELECT export_folder,pending_export_folder FROM sites"
        ).fetchone() == ("WY2026_FIELD-1_20260210", None)
    finally:
        conn.close()


def _first_import(label, photo=b"field photo"):
    """A pit with a photo on the laptop, and on the main computer after one import."""
    reset_source(); first = archive_source()
    if photo:
        add_source_attachment(first["site_id"], photo)
    bundle_for(TMP / f"{label}-1.zip")
    db, exports = new_destination(label)
    return first["site_id"], db, exports


def _import(bundle, db, exports):
    return SRC.transfer.import_transfer(bundle, destination_owner="local", db_path=db,
                                        export_dir=exports)["items"][0]


def test_recovering_a_cut_off_import_on_home_brings_its_photos():
    """The database had the photos, the folder did not yet: Recover finished the
    pit without them, and importing again said "already"."""
    DST = load_instance("_cryopit_transfer_cut", TMP / "cut" )
    db, exports = Path(DST.db.DB_PATH), Path(DST.archive_lifecycle.EXPORT_DIR)
    for photo_only in (False, True):
        for path in (db, exports):
            shutil.rmtree(path, ignore_errors=True)
            path.unlink(missing_ok=True) if path.is_file() else None
        reset_source(); first = archive_source()
        if photo_only:
            bundle_for(TMP / "cut.zip"); _import(TMP / "cut.zip", db, exports)
        add_source_attachment(first["site_id"], b"field photo")
        bundle_for(TMP / "cut.zip")
        with patch.object(SRC.transfer, "_publish_import", side_effect=KeyboardInterrupt):
            try:
                _import(TMP / "cut.zip", db, exports)
            except KeyboardInterrupt:
                pass
        folder = exports / "WY2026_FIELD-1_20260210"
        assert not (folder / "uploads/pitwall/wall.jpg").exists()
        assert DST.archive_lifecycle.recover_pending(first["site_id"], render_ok)["ok"]
        assert (folder / "uploads/pitwall/wall.jpg").read_bytes() == b"field photo"
        assert not (exports / ".transfer-staging").exists()
        assert _import(TMP / "cut.zip", db, exports)["result"] == "already"


def test_a_pit_changed_only_on_the_main_computer_is_no_conflict():
    site_id, db, exports = _first_import("ahead")
    _import(TMP / "ahead-1.zip", db, exports)
    central_edit(db, site_id, payload(density=275), "local")
    assert _import(TMP / "ahead-1.zip", db, exports)["result"] == "already"
    # The laptop only has another photo: it is added, and the change here stays.
    add_source_attachment(site_id, b"another photo", category="sheet")
    bundle_for(TMP / "ahead-2.zip")
    assert _import(TMP / "ahead-2.zip", db, exports)["result"] == "imported"
    conn = sqlite3.connect(db)
    try:
        assert conn.execute("SELECT value_a FROM layers WHERE kind='density'").fetchone()[0] == 275
        assert conn.execute("SELECT COUNT(*) FROM site_revisions").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM attachments").fetchone()[0] == 2
        assert conn.execute("SELECT pending_export_folder FROM sites").fetchone()[0] is None
    finally:
        conn.close()
    assert (exports / "WY2026_FIELD-1_20260210/uploads/sheet/wall.jpg").read_bytes() == b"another photo"


def test_importing_again_brings_back_a_photo_file_that_went_missing():
    site_id, db, exports = _first_import("missing")
    _import(TMP / "missing-1.zip", db, exports)
    photo = exports / "WY2026_FIELD-1_20260210/uploads/pitwall/wall.jpg"
    photo.unlink()
    conn = sqlite3.connect(db)
    conn.execute("UPDATE attachments SET storage_status='missing'")   # as Check files notes it
    conn.commit(); conn.close()
    assert _import(TMP / "missing-1.zip", db, exports)["result"] == "imported"
    assert photo.read_bytes() == b"field photo"
    conn = sqlite3.connect(db)
    try:
        assert conn.execute("SELECT storage_status FROM attachments").fetchone()[0] == "stored"
    finally:
        conn.close()


def test_a_damaged_transfer_file_is_refused_in_one_sentence():
    _site_id, db, _exports = _first_import("damaged")
    good = (TMP / "damaged-1.zip").read_bytes()
    bad = TMP / "damaged-2.zip"
    for data in (good[:len(good) // 2], b"", b"\xff\xd8\xff" + bytes(500)):
        bad.write_bytes(data)
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            code = SRC.transfer.main(["--data-dir", str(TMP / "damaged-data"), "import", str(bad),
                                      "--owner", "local"])
        assert code == 2 and said.getvalue().startswith(
            "NOT DONE: This ZIP is damaged or not complete."), said.getvalue()
    assert not (TMP / "damaged-data").exists()


if __name__ == "__main__":
    tests = sorted((name, fn) for name, fn in globals().items()
                   if name.startswith("test_") and callable(fn))
    for name, test in tests:
        test()
        print("PASS", name)
    print(f"{len(tests)} field-transfer tests passed")
