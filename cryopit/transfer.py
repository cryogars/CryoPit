"""A pit as one file, and what adding such a file to a CryoPit does.

    WY2027_Ridge_20270112.zip
      cryopit.json    the pit's record: all its versions, its photographs, who
                      made the file, and the size and checksum of what follows
      csv/            the pit's folder, as it is in exports
      figures/
      uploads/

It is the one file CryoPit hands out: the backup folder keeps one for each pit
(backup_folder.py), and a file to send by email holds several (send.py). Without
CryoPit it is a ZIP like any other, with the CSV files, the figures and the
photographs.

Adding one merges no rows. The file has the pit's identity and all its versions.
A pit here is replaced only by a version that grew out of it, the photographs of
both are kept, and a pit that was changed on both sides waits for someone to say
which version counts (settled()).

    python -m cryopit.transfer export --output pits.zip
    python -m cryopit.transfer export --everyone --output all.zip
    python -m cryopit.transfer import pits.zip --owner NAME --dry-run
    python -m cryopit.transfer import pits.zip --owner NAME
    python -m cryopit.transfer import "CryoPit backup/Ben's laptop" --owner NAME
"""
from __future__ import annotations

import argparse
import contextlib
import json
import re
import shutil
import sys
import tempfile
import uuid
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from . import __version__
from .archive_lifecycle import (_marker_data, _read_marker, _replace_generated, _write_marker,
                                derive_export_folder, payload_digest)
from .attachment_limits import ATTACH_CATEGORIES, ATTACH_PIT_LIMITS, ATTACH_TOTAL, STRAT_PER_LAYER
from .attachment_storage import (IMPORT_STAGING, check_files, clear_import_staging,
                                 target_relpath)
from .auth import normalize_identity
from .config import DATA_DIR, DB_PATH, DEV_USER, EXPORT_DIR, campaign_for
from .db import get_conn, init_db, open_readonly
from .fileutil import (DAMAGED, add_to_zip, is_desktop_file, sha256_file, stop_reason,
                       zip_member_digest)
from .layer_photos import depths, filed_as, filed_here, filed_there, followed, refile, refiled
from .repository import _site_values, _validate_payload, _write_children
from .revisions import PAYLOAD_VERSION, canonical_json, ensure_installation_id, record_hash
from .storage_lifecycle import (MaintenanceBusy, durable_copy, durable_rename, durable_replace,
                                durable_rmtree, fsync_file, give_to_its_account, maintenance,
                                scratch, scratch_file, storage_lock, sync_tree)

FORMAT = "cryopit-pit-v1"
MANIFEST = "cryopit.json"
MAX_MEMBERS = 10_000
MAX_UNCOMPRESSED = 20 * 1024 * 1024 * 1024
MAX_RECORD = 64 * 1024 * 1024       # cryopit.json itself
FOLDERS = ("csv", "figures", "uploads")
# A name that is one on Windows too, where "C:" is a disk, and not a hidden one.
_NAME = re.compile(r'(?!\.)[^<>:"/\\|?*\x00-\x1f]+(?<![. ])')


class TransferError(RuntimeError):
    """Why a pit was not written or not added, in the user's words."""


NEWER = "It was made with a newer CryoPit. Update CryoPit here."


def _changed(what):
    """The checksums are right and the rest is not, or the other way round."""
    return TransferError(f"This ZIP was changed after CryoPit made it ({what}). "
                         "Copy it again from where it was made.")


def safe_member(info: zipfile.ZipInfo) -> bool:
    name = info.filename
    p = PurePosixPath(name)
    if not name or name.startswith(("/", "\\")) or "\\" in name:
        return False
    if any(part in {"", ".", ".."} for part in p.parts):
        return False
    mode = (info.external_attr >> 16) & 0o170000
    if mode == 0o120000:  # symlink
        return False
    if info.flag_bits & 0x1:  # encrypted
        return False
    return True


def _zip_members(zf: zipfile.ZipFile):
    infos = zf.infolist()
    if len(infos) > MAX_MEMBERS:
        raise _changed("too many files")
    total = 0
    seen = set()
    for info in infos:
        if not safe_member(info):
            raise _changed(f"a file called {info.filename!r}")
        if info.filename in seen:
            raise _changed(f"{info.filename} is in it twice")
        seen.add(info.filename)
        total += info.file_size
        if total > MAX_UNCOMPRESSED:
            raise _changed("too large")
        yield info


def _attachment_key(item):
    return (
        item["category"], item["sha256"],
        item.get("top_cm"), item.get("bottom_cm"),
    )


def _bundle_capacity_error(record):
    """What is over a limit in one pit's photographs, stored and expected."""
    items = record["attachments"] + [
        {**upload, "filename": upload.get("original_filename")}
        for upload in record["attachment_uploads"] if upload.get("status") == "pending"]
    if len(items) > ATTACH_TOTAL:
        return f"more than {ATTACH_TOTAL} photographs"
    kinds = Counter(item.get("category") for item in items)
    for category, limit in ATTACH_PIT_LIMITS.items():
        if kinds[category] > limit:
            return f"more than {limit} {_CATEGORY[category]}"
    layers = Counter((item.get("top_cm"), item.get("bottom_cm"))
                     for item in items if item.get("category") == "stratigraphy")
    if any(count > STRAT_PER_LAYER for count in layers.values()):
        return f"more than {STRAT_PER_LAYER} photographs of a layer"
    if kinds["sheet"] > 1 and any(_is_pdf(item) for item in items if item.get("category") == "sheet"):
        return "a PDF beside other pit sheets"
    return None


def _is_pdf(item):
    return (item.get("mime_type") == "application/pdf"
            or str(item.get("filename") or "").lower().endswith(".pdf"))


# Starting clears what a crash or a power cut left half done.
_REOPEN = "Close CryoPit and open it again."
_ARCHIVE_AGAIN = "Open the pit and archive it again."


def _source_attachment_rows(conn, site_id, folder: Path, replaces):
    """The pit's photographs, and each one's key by its row number: None for one
    that is left out because its file is gone (``replaces``: create_transfer)."""
    kept = {digest for _category, digest, *_ in replaces or ()}
    rows = conn.execute(
        """SELECT attachment_id,category,filename,sha256,top_cm,bottom_cm,
                  uploaded_at,pending_delete,trash_relpath
             FROM attachments WHERE site_id=? ORDER BY attachment_id""",
        (site_id,),
    ).fetchall()
    out = []
    by_id = {}
    for row in rows:
        (attachment_id, category, filename, digest, top, bottom, uploaded_at,
         pending_delete, trash_relpath) = row
        if pending_delete or trash_relpath:
            raise TransferError(
                f"Pit {site_id} has a photo that is still being deleted. {_REOPEN}"
            )
        rel = target_relpath(category, top, bottom, filename)
        path = folder / rel
        item = {
            "category": category, "filename": filename, "sha256": digest,
            "top_cm": top, "bottom_cm": bottom, "uploaded_at": uploaded_at,
            "relpath": rel,
        }
        if not path.is_file():
            if replaces is None:
                raise TransferError(
                    f"Pit {site_id} is missing a photo file. Open the pit and see Attachments."
                )
            if digest in kept:
                raise TransferError(
                    f"Pit {site_id} is missing a photo that the backup still has. "
                    "Restore it below, or delete it in Attachments."
                )
            by_id[attachment_id] = None
            continue
        if sha256_file(path) != digest:
            raise TransferError(
                f"Pit {site_id} has a photo that was changed outside CryoPit: {filename}. "
                "Delete it in Attachments and add it again."
            )
        out.append(item)
        by_id[attachment_id] = _attachment_key(item)
    return out, by_id


def _source_upload_rows(conn, site_id, attachment_by_id):
    rows = conn.execute(
        """SELECT queue_id,category,original_filename,mime_type,size_bytes,
                  client_sha256,top_cm,bottom_cm,status,attachment_id,last_error,
                  publication_state,staged_relpath,target_relpath,server_sha256,
                  created_at,updated_at
             FROM attachment_uploads WHERE site_id=? ORDER BY created_at,queue_id""",
        (site_id,),
    ).fetchall()
    out = []
    for row in rows:
        (queue_id, category, filename, mime, size, client_sha, top, bottom,
         status, attachment_id, last_error, publication_state, staged_rel,
         target_rel, server_sha, created_at, updated_at) = row
        # A stored photo keeps server_sha, its fingerprint, and so does one that
        # was deleted here. On its way in, a photo has it as well.
        if status == "pending" and (publication_state or staged_rel or target_rel or server_sha):
            raise TransferError(
                f"Pit {site_id} has a photo that was still arriving. {_REOPEN}"
            )
        attachment_key = None
        if status == "stored":
            if attachment_id not in attachment_by_id:
                raise TransferError(
                    f"Pit {site_id} has a stored queue item without a stored attachment."
                )
            attachment_key = attachment_by_id[attachment_id]
            if attachment_key is None:
                continue            # its file is gone, and it was left out
        out.append({
            "queue_id": queue_id, "category": category,
            "original_filename": filename, "mime_type": mime,
            "size_bytes": size, "client_sha256": client_sha,
            "top_cm": top, "bottom_cm": bottom, "status": status,
            "attachment_key": list(attachment_key) if attachment_key else None,
            "last_error": last_error, "created_at": created_at,
            "updated_at": updated_at,
        })
    return out


def _source_revisions(conn, site_id, current_revision_id):
    rows = conn.execute(
        """SELECT revision_id,parent_revision_id,revision_number,payload_version,
                  record_hash,raw_json,source_installation_id,source_owner,
                  created_at,imported_at,import_bundle_id
             FROM site_revisions WHERE site_id=? ORDER BY revision_number""",
        (site_id,),
    ).fetchall()
    if not rows or not current_revision_id:
        raise TransferError(f"Pit {site_id} has no revision history; initialize the database first.")
    out = []
    previous = None
    for row in rows:
        (revision_id, parent, number, payload_version, digest, raw_json,
         source_installation_id, source_owner, created_at, imported_at,
         import_bundle_id) = row
        try:
            payload = json.loads(raw_json)
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            raise TransferError(f"Revision {revision_id} has invalid JSON.") from exc
        if record_hash(payload) != digest:
            raise TransferError(f"Revision {revision_id} checksum does not match its JSON.")
        if number != len(out) + 1 or parent != previous:
            raise TransferError(f"Pit {site_id} revision ancestry is not a continuous chain.")
        out.append({
            "revision_id": revision_id, "parent_revision_id": parent,
            "revision_number": number, "payload_version": payload_version,
            "record_hash": digest, "payload": payload,
            "source_installation_id": source_installation_id,
            "source_owner": source_owner, "created_at": created_at,
            "imported_at": imported_at, "import_bundle_id": import_bundle_id,
        })
        previous = revision_id
    if out[-1]["revision_id"] != current_revision_id:
        raise TransferError(f"Pit {site_id} current revision is not the tip of its history.")
    return out


def create_transfer(output, site_id, *, db_path=DB_PATH, export_dir=EXPORT_DIR, owner=DEV_USER,
                    gate=maintenance, replaces=None, photos=True, made_on=""):
    """Write one pit's file, read it back, and return its record.

    ``gate`` keeps the changes of a CryoPit that is open out meanwhile. A CryoPit
    needs none for its own pits: the storage lock is enough.

    A photograph whose file is gone stops this. With ``replaces``, the photographs
    in the older copy of the pit that this one will replace, it is left out
    instead, so that it does not keep the rest of its pit from being copied. But
    when the older copy has it, that copy must stay, and so it is an error again.

    ``photos`` False leaves out all of them, for a file that fits an email."""
    output, export_dir, db_path = (Path(p).resolve() for p in (output, export_dir, db_path))
    owner = _identity(owner)
    export_dir.mkdir(parents=True, exist_ok=True)
    pit_id = None
    try:
        with scratch(export_dir.parent) as tmp:
            stage = Path(tmp)
            with gate(export_dir), storage_lock(export_dir):
                init_db(db_path)
                with contextlib.closing(get_conn(db_path)) as conn:
                    row = _site(conn, owner, site_id)
                    pit_id = row[1]
                    record = _stage_pit(conn, row, export_dir, stage, owner, replaces, photos)
            return _write_bundle(stage, output, {
                "format": FORMAT, "bundle_id": str(uuid.uuid4()),
                "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "made_on": made_on, "cryopit_version": __version__, **record})
    except TransferError as exc:    # people know a pit by its Pit ID
        raise TransferError(str(exc).replace(f"Pit {site_id}", pit_id or "This pit")) from exc


def _identity(owner):
    try:
        return normalize_identity(owner)
    except ValueError as exc:
        raise TransferError(f"{owner!r} is no name an account can have.") from exc


def _site(conn, owner, site_id):
    row = conn.execute(
        """SELECT site_id,pit_id,raw_json,current_revision_id,export_folder,
                  pending_export_folder,created_at,updated_at
             FROM sites WHERE owner=? AND site_id=?""", (owner, str(site_id))).fetchone()
    if not row:
        raise TransferError("This pit is not here any more.")
    return row


def _stage_pit(conn, row, export_dir: Path, stage: Path, owner, replaces, photos):
    """Check one pit, copy its folder to stage, and return its record."""
    (site_id, pit_id, raw_json, current_revision_id, export_folder,
     pending_export_folder, created_at, updated_at) = row
    if pending_export_folder or not export_folder:
        raise TransferError(
            f"Pit {site_id} has an archive that was interrupted. Recover it on Home, "
            "under Needs attention."
        )
    try:
        payload = json.loads(raw_json or "{}")
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise TransferError(f"Pit {site_id} has unreadable raw JSON.") from exc
    err = _validate_payload(payload)
    if err:     # archived before CryoPit checked for this
        raise TransferError(f"Pit {site_id} has something to correct: {err} {_ARCHIVE_AGAIN}")
    if export_folder != derive_export_folder(payload):
        raise TransferError(
            f"Pit {site_id} has a folder with another pit's name, {export_folder}. {_ARCHIVE_AGAIN}")
    folder = export_dir / export_folder
    if not folder.is_dir():
        raise TransferError(f"Pit {site_id} has no folder in exports any more. Put {export_folder} "
                            "back there, or open the pit and archive it again.")
    marker = _read_marker(folder)
    if not marker or marker.get("site_id") != site_id or \
            marker.get("payload_sha256") != payload_digest(payload):
        raise TransferError(
            f"Pit {site_id} has a folder in exports that is not of its latest version. {_ARCHIVE_AGAIN}")
    if not (folder / "csv").is_dir() or not (folder / "figures").is_dir():
        raise TransferError(f"Pit {site_id} is missing its CSV files or figures. {_ARCHIVE_AGAIN}")

    if replaces is not None:
        check_files(conn, site_id, folder)      # Home says so, also of what is left out
    if photos:
        attachments, by_id = _source_attachment_rows(conn, site_id, folder, replaces)
        uploads = _source_upload_rows(conn, site_id, by_id)
    else:
        attachments, uploads = [], []
    [stored] = conn.execute("SELECT COUNT(*) FROM attachments WHERE site_id=?", (site_id,)).fetchone()
    revisions = _source_revisions(conn, site_id, current_revision_id)
    if canonical_json(revisions[-1]["payload"]) != canonical_json(payload):
        raise TransferError(f"Pit {site_id} raw JSON differs from its current revision.")
    _copy_folder(folder, stage, {item["relpath"] for item in attachments})
    return {
        "site_id": site_id, "pit_id": pit_id, "export_folder": export_folder,
        "source_owner": owner, "source_installation_id": ensure_installation_id(conn),
        "created_at": created_at, "updated_at": updated_at,
        "payload_version": PAYLOAD_VERSION, "current_revision_id": current_revision_id,
        "revisions": revisions, "attachments": attachments, "attachment_uploads": uploads,
        "photos_left_out": stored - len(attachments),
    }


def _copy_folder(folder: Path, target: Path, photos):
    """The pit's folder, without what is not the pit's: a file someone put there,
    which CryoPit does not know, and what is hidden, such as one it set aside or
    another program's own. They stay where they are, and no longer keep the whole
    pit out of the backup. What CryoPit itself has not finished is in the
    database, and was refused before this."""
    def others(where, names):
        inside = Path(where).relative_to(folder)
        for name in names:
            path, rel = Path(where) / name, (inside / name).as_posix()
            if (path.is_symlink() or is_desktop_file(name) or not _NAME.fullmatch(name)
                    or rel.split("/")[0] not in FOLDERS or (rel in FOLDERS and not path.is_dir())
                    or (rel.startswith("uploads/") and path.is_file() and rel not in photos)):
                yield name
    shutil.copytree(folder, target, ignore=lambda where, names: list(others(where, names)),
                    dirs_exist_ok=True)


def _write_bundle(stage: Path, output: Path, record):
    files = [{"path": path.relative_to(stage).as_posix(), "size": path.stat().st_size,
              "sha256": sha256_file(path)}
             for path in sorted(stage.rglob("*")) if path.is_file()]
    record = {**record, "files": files}
    temp_output = scratch_file(output.parent, ".zip")
    try:
        with zipfile.ZipFile(temp_output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6,
                             strict_timestamps=False) as zf:
            zf.writestr(MANIFEST, json.dumps(record, indent=1, ensure_ascii=False) + "\n")
            for item in files:
                add_to_zip(zf, stage / item["path"], item["path"])
        fsync_file(temp_output)
        # Read it back before giving it its name: this finds rows that do not
        # agree with each other as well as a ZIP that did not come out right.
        verify_transfer(temp_output)
        durable_replace(temp_output, output)
    finally:
        temp_output.unlink(missing_ok=True)
    return record


def verify_transfer(bundle):
    """Check a pit's file whole: the ZIP, every checksum, the pit's versions and
    its record. Returns {"record", "bundle_sha256"}."""
    bundle = Path(bundle)
    if not bundle.is_file():
        raise TransferError(f"There is no file {bundle}.")
    try:
        with zipfile.ZipFile(bundle) as zf:
            members = {info.filename for info in _zip_members(zf) if not info.is_dir()}
            record = read_record(zf)
            _check_identity(record)
            _check_versions(record)
            _check_photos(record)
            _check_files(zf, members, record)
    except DAMAGED:
        raise
    except (LookupError, TypeError, ValueError, AttributeError, RecursionError) as exc:
        raise _changed("its record is not whole") from exc
    return {"record": record, "bundle_sha256": sha256_file(bundle)}


def read_record(zf):
    """The record in a pit's open ZIP. Only its format is checked."""
    try:
        info = zf.getinfo(MANIFEST)
    except KeyError as exc:
        raise TransferError("There are no pits from CryoPit in this ZIP.") from exc
    if info.file_size > MAX_RECORD:
        raise _changed("its record is too large")
    return parse_record(zf.read(info))


def parse_record(raw):
    try:
        record = json.loads(raw)
        ours = str(record["format"]).startswith("cryopit-pit-")
    except (LookupError, TypeError, ValueError, RecursionError) as exc:
        raise _changed("its record is not whole") from exc
    if not ours:
        raise _changed("its record is not whole")
    if record["format"] != FORMAT or record.get("payload_version") != PAYLOAD_VERSION:
        raise TransferError(NEWER)
    return record


def _proper(value, what, as_written):
    """The value, when it is written the way CryoPit writes it."""
    with contextlib.suppress(ValueError, TypeError, AttributeError):
        if as_written(value) == value:
            return value
    raise _changed(what)


def _uuid(value, what):
    return _proper(value, what, lambda v: str(uuid.UUID(v)))


def _account(value, what):
    return _proper(value, what, normalize_identity)


def _check_identity(record):
    """Who made it, and a pit that this CryoPit could have archived itself."""
    _uuid(record["site_id"], "its site_id")
    _uuid(record["bundle_id"], "its bundle_id")
    _uuid(record["source_installation_id"], "its source provenance")
    _account(record["source_owner"], "its source owner")
    if not isinstance(record["made_on"], str) or not isinstance(record["photos_left_out"], int):
        raise _changed("its record is not whole")
    payload = record["revisions"][-1]["payload"]
    if not record["pit_id"] or record["pit_id"] != payload["meta"]["pit_id"]:
        raise _changed("its Pit ID")
    err = _validate_payload(payload)
    if err:
        raise TransferError(f"It has something to correct where it was made: {err}")
    if record["export_folder"] != derive_export_folder(payload):
        raise _changed("its folder's name")


def _check_versions(record):
    """The versions follow each other from the first to the one that counts."""
    before, seen = None, set()
    for number, revision in enumerate(record["revisions"], 1):
        rid = _uuid(revision["revision_id"], f"version {number}")
        if (rid in seen or revision["revision_number"] != number
                or revision["parent_revision_id"] != before):
            raise _changed(f"version {number} does not follow the one before it")
        if revision["payload_version"] != PAYLOAD_VERSION:
            raise TransferError(NEWER)
        if not isinstance(revision["payload"], dict) or \
                record_hash(revision["payload"]) != revision["record_hash"]:
            raise _changed(f"checksum of version {number}")
        _uuid(revision["source_installation_id"], f"source provenance of version {number}")
        _account(revision["source_owner"], f"source owner of version {number}")
        seen.add(rid)
        before = rid
    if record["current_revision_id"] != before:
        raise _changed("its latest version")


def _check_photos(record):
    """What the record says of its photographs is in order, within the limits."""
    keys = set()
    for item in record["attachments"]:
        digest = item["sha256"]
        if item["category"] not in ATTACH_CATEGORIES or len(digest) != 64 or \
                set(digest) - set("0123456789abcdef"):
            raise _changed("a photograph's record")
        if _attachment_key(item) in keys:
            raise _changed(f"{item['filename']} is in it twice")
        keys.add(_attachment_key(item))
        if item["relpath"] != target_relpath(item["category"], item["top_cm"], item["bottom_cm"],
                                             item["filename"]):
            raise _changed(f"the place of {item['filename']}")
    queue_ids = set()
    for upload in record["attachment_uploads"]:
        queue_id = _uuid(upload["queue_id"], "a photograph's record")
        if queue_id in queue_ids or upload["status"] not in ("pending", "stored", "cancelled"):
            raise _changed("a photograph's record")
        queue_ids.add(queue_id)
        if upload["status"] == "stored" and tuple(upload["attachment_key"] or ()) not in keys:
            raise _changed(f"{upload['original_filename']} is not in it")
    over = _bundle_capacity_error(record)
    if over:
        raise _changed(over)


def _check_files(zf, members, record):
    """The ZIP has the files its record names, whole, and nothing else."""
    declared = {item["path"]: item for item in record["files"]}
    if len(declared) != len(record["files"]) or members != set(declared) | {MANIFEST}:
        raise _changed("a file is missing or was added")
    for name, item in declared.items():
        top, *inside = name.split("/")
        if top not in FOLDERS or not inside or not all(map(_NAME.fullmatch, inside)):
            raise _changed(f"a file called {name!r}")
        size, digest = zip_member_digest(zf, zf.getinfo(name))
        if (size, digest) != (item["size"], item["sha256"]):
            raise _changed(f"checksum of {name}")
    if not {"csv", "figures"} <= {name.split("/")[0] for name in declared}:
        raise _changed("no CSV files or figures")
    photos = {item["relpath"]: item["sha256"] for item in record["attachments"]}
    if len(photos) != len(record["attachments"]) or photos != {
            name: item["sha256"] for name, item in declared.items() if name.startswith("uploads/")}:
        raise _changed("its photographs")


def _attachments_here(conn, site_id, folder: Path):
    """The attachments a pit has here, files included, and the fingerprints of
    those whose file went missing: importing again brings it back."""
    here, lost = set(), set()
    for category, digest, top, bottom, filename in conn.execute(
            "SELECT category,sha256,top_cm,bottom_cm,filename FROM attachments WHERE site_id=?",
            (site_id,)):
        if (folder / target_relpath(category, top, bottom, filename)).is_file():
            here.add((category, digest, top, bottom))
        else:
            lost.add(digest)
    return here, lost


def deleted_photos(conn, site_id):
    """The photographs that were deleted from a pit here, and not added again.
    Another laptop may still have them. What someone deleted stays deleted:
    adding that laptop's pit leaves them out, and nothing else of it."""
    return {tuple(row) for row in conn.execute(
        """SELECT u.category,u.server_sha256,u.top_cm,u.bottom_cm FROM attachment_uploads u
            WHERE u.site_id=? AND u.status='cancelled' AND u.server_sha256 IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM attachments a WHERE a.site_id=u.site_id
                     AND a.category=u.category AND a.sha256=u.server_sha256
                     AND a.top_cm IS u.top_cm AND a.bottom_cm IS u.bottom_cm)""", (site_id,))}


_CATEGORY = {"sheet": "pit sheets", "pitwall": "photographs of the pit wall",
             "stratigraphy": "photographs of its layers"}


def _capacity_error(conn, record, deleted, moved):
    """Return a merge-capacity conflict without changing destination state.
    ``moved``: where the photographs here will be filed (layer_photos.followed)."""
    site_id, stored = record["site_id"], []
    for category, digest, top, bottom, filename in conn.execute(
            "SELECT category,sha256,top_cm,bottom_cm,filename FROM attachments WHERE site_id=?",
            (site_id,)):
        top, bottom = moved.get((category, digest, top, bottom), (top, bottom))
        stored.append({"category": category, "sha256": digest, "top_cm": top,
                       "bottom_cm": bottom, "filename": filename})
    stored_keys = {_attachment_key(item) for item in stored}
    for item in record.get("attachments") or []:
        if _attachment_key(item) not in stored_keys | deleted:
            stored.append(item)
            stored_keys.add(_attachment_key(item))

    pending = [
        {"queue_id": r[0], "category": r[1], "top_cm": r[2],
         "bottom_cm": r[3], "filename": r[4], "mime_type": r[5]}
        for r in conn.execute(
            """SELECT queue_id,category,top_cm,bottom_cm,original_filename,mime_type
                 FROM attachment_uploads WHERE site_id=? AND status='pending'""",
            (site_id,),
        )
    ]
    existing_upload_ids = {r[0] for r in conn.execute(
        "SELECT queue_id FROM attachment_uploads WHERE site_id=?", (site_id,)
    )}
    pending_ids = {item["queue_id"] for item in pending}
    for upload in record.get("attachment_uploads") or []:
        if upload.get("status") == "pending" and upload["queue_id"] not in existing_upload_ids:
            pending.append({
                "queue_id": upload["queue_id"], "category": upload["category"],
                "top_cm": upload.get("top_cm"), "bottom_cm": upload.get("bottom_cm"),
                "filename": upload["original_filename"],
                "mime_type": upload.get("mime_type"),
            })
            pending_ids.add(upload["queue_id"])

    too_many = "With the photographs in the copy this pit would have more than"
    if len(stored) + len(pending) > ATTACH_TOTAL:
        return f"{too_many} {ATTACH_TOTAL} files."
    for category, limit in ATTACH_PIT_LIMITS.items():
        count = sum(1 for item in stored + pending if item["category"] == category)
        if count > limit:
            return f"{too_many} {limit} {_CATEGORY[category]}."
    intervals = Counter(
        (item.get("top_cm"), item.get("bottom_cm"))
        for item in stored + pending if item["category"] == "stratigraphy"
    )
    for (top, bottom), count in intervals.items():
        if count > STRAT_PER_LAYER:
            return f"{too_many} {STRAT_PER_LAYER} photographs of the layer from {top} to {bottom} cm."
    sheets = [item for item in stored + pending if item["category"] == "sheet"]
    if len(sheets) > 1 and any(map(_is_pdf, sheets)):
        return "With the pit sheet in the copy this pit would have a PDF and another sheet too."
    return None


def _same_folder(one: Path, other: Path):
    """One folder under two names: only capitals differ, on a disk that ignores them."""
    with contextlib.suppress(OSError):
        return one.samefile(other)
    return False


def _folder_taken(conn, record, owner, export_dir: Path, current=None):
    """Why a pit cannot have its folder here, or None. A folder's name keeps only
    letters, digits, - and _, so "Pit 1" and "Pit_1" have the same."""
    site_id, desired = record["site_id"], record["export_folder"]
    holder = conn.execute(
        "SELECT pit_id,owner FROM sites WHERE site_id<>? AND (lower(export_folder)=lower(?) "
        "OR lower(pending_export_folder)=lower(?))", (site_id, desired, desired),
    ).fetchone() if conn else None
    if holder:
        whose = f"pit {holder[0]}" if holder[1] == owner else "a pit of another account"
        return (f"Its folder would have the same name as that of {whose} here. "
                "Change one of the two Pit IDs.")
    there = export_dir / desired
    if not there.exists() or (current and _same_folder(there, export_dir / current)):
        return None
    if not current and (_read_marker(there) or {}).get("site_id") == site_id:
        return None         # its own: the database was lost, and the folders were not
    return f"The folder {desired} is in exports here, and no pit has it. Move it out of exports."


def compare(conn, record, owner, export_dir: Path):
    """What adding this pit would do here, in one word and one sentence: it is
    "new", "fast_forward" (a newer version), "attachments" (more photographs), or
    "already" here; "both" were changed; "resume" an import that stopped halfway;
    or a "conflict" that someone has to put right first.

    ``record`` is the record in a pit's file, or its line in a backup folder's
    index (backup_folder.py): the same names without the contents."""
    site_id, pit_id, desired = record["site_id"], record["pit_id"], record["export_folder"]

    # A pit in Recently Deleted keeps its identity and revisions there; taking
    # it in as new would leave two copies that cannot both be restored.
    if conn.execute("SELECT 1 FROM deleted_pits WHERE site_id=?", (site_id,)).fetchone():
        return "conflict", (f"{pit_id} is in Recently Deleted here. Restore it, or delete it "
                            "there for good, then try again.")

    for revision in record["revisions"]:
        row = conn.execute(
            "SELECT site_id,record_hash FROM site_revisions WHERE revision_id=?",
            (revision["revision_id"],),
        ).fetchone()
        if row and row != (site_id, revision.get("record_hash", row[1])):
            return "conflict", f"Revision ID {revision['revision_id']} already identifies another record."
    for upload in record.get("attachment_uploads") or []:
        row = conn.execute("SELECT site_id FROM attachment_uploads WHERE queue_id=?",
                           (upload["queue_id"],)).fetchone()
        if row and row[0] != site_id:
            return "conflict", f"Photo queue ID {upload['queue_id']} belongs to another pit."

    # The copy has the version that is here, or one this pit had before it was
    # changed here: either way only photographs can be new, and the pit keeps
    # its name.
    tip = record["revisions"][-1]["revision_id"]
    known = conn.execute("SELECT 1 FROM site_revisions WHERE revision_id=?", (tip,)).fetchone()
    duplicate = not known and conn.execute(
        "SELECT date FROM sites WHERE owner=? AND pit_id=? AND site_id<>?",
        (owner, pit_id, site_id),
    ).fetchone()
    if duplicate:
        return "conflict", f"Pit ID {pit_id} is already used here, by another pit of {duplicate[0]}."

    row = conn.execute(
        """SELECT owner,current_revision_id,export_folder,pending_export_folder
             FROM sites WHERE site_id=?""", (site_id,)
    ).fetchone()
    if not row:
        taken = _folder_taken(conn, record, owner, export_dir)
        return ("conflict", taken) if taken else ("new", "New pit.")
    row_owner, destination_revision, export_folder, pending = row
    if row_owner != owner:
        return "conflict", "This pit belongs to another account here."

    # A version that grew out of the one here knows all there are here.
    here = {r[0] for r in conn.execute("SELECT revision_id FROM site_revisions WHERE site_id=?",
                                       (site_id,))}
    grown = not known and here <= {r["revision_id"] for r in record["revisions"]}

    record, moved = _filed_alike(conn, record, theirs=grown)
    deleted = filed_as(deleted_photos(conn, site_id), moved)
    has_upload_updates = False
    for upload in record.get("attachment_uploads") or []:
        destination_upload = conn.execute(
            """SELECT u.status,a.category,a.sha256,a.top_cm,a.bottom_cm
                 FROM attachment_uploads u
                 LEFT JOIN attachments a ON a.attachment_id=u.attachment_id
                WHERE u.queue_id=?""",
            (upload["queue_id"],),
        ).fetchone()
        if destination_upload is None:
            if tuple(upload.get("attachment_key") or []) not in deleted:
                has_upload_updates = True
            continue
        destination_status = destination_upload[0]
        incoming_status = upload["status"]
        if destination_status == incoming_status:
            if incoming_status == "stored":
                # its layer aside: that may have been corrected on one side
                if tuple(destination_upload[1:3]) != tuple(upload.get("attachment_key") or [])[:2]:
                    return "conflict", (
                        f"Photo queue ID {upload['queue_id']} identifies different stored content."
                    )
            continue
        # Stored or cancelled, it is settled here: a photograph that is still
        # expected there, or was deleted there, changes nothing. One that was
        # deleted here stays deleted (deleted_photos).
        if destination_status == "pending":
            has_upload_updates = True

    capacity_error = _capacity_error(conn, record, deleted, moved)
    if capacity_error:
        return "conflict", capacity_error

    if pending:
        if pending == desired and destination_revision == tip:
            return "resume", "An earlier import stopped halfway."
        return "conflict", ("This pit is not finished here. Recover it on Home, under Needs "
                            "attention, then try again.")

    if destination_revision != tip and not grown \
            and not (export_dir / (export_folder or desired)).is_dir():     # moved or deleted by hand
        return "conflict", ("Its folder is not in exports here any more. Open the pit, press "
                            "Archive Changes, then try again.")
    if known:
        if not (export_dir / (export_folder or desired)).is_dir():
            return "attachments", "Its folder is not in exports here any more, and comes back."
        incoming = {_attachment_key(a) for a in record.get("attachments") or []}
        here, lost = _attachments_here(conn, site_id, export_dir / export_folder)
        if (incoming - deleted - filed_as(here, moved) or has_upload_updates
                or lost & {digest for _category, digest, *_ in incoming}):
            return "attachments", "The copy has more photographs."
        return "already", ("Here already." if destination_revision == tip
                           else "Here already, and changed since.")
    if grown:
        taken = _folder_taken(conn, record, owner, export_dir, export_folder)
        return ("conflict", taken) if taken else ("fast_forward", "The copy is newer.")
    return "both", "Changed here and in the copy."


def _filed_alike(conn, record, theirs):
    """The layer photographs of both sides under the depths of the version that
    counts, the copy's (``theirs``) or the one here: (the record, {photograph
    here: its new depths})."""
    site_id = record["site_id"]
    here, there, deleted = filed_here(conn, site_id), filed_there(record), deleted_photos(conn, site_id)
    if here == there and not (theirs and deleted):
        return record, {}
    versions = [depths(r["payload"]) for r in record["revisions"] if "payload" in r]
    versions += [depths(json.loads(raw)) for raw, in conn.execute(
        "SELECT raw_json FROM site_revisions WHERE site_id=?", (site_id,))]
    if theirs:
        layers = record.get("layers") or depths(record["revisions"][-1].get("payload") or {})
        there_now, here_now = followed(there, here, layers, versions, others_deleted=deleted)
    else:
        [raw] = conn.execute("SELECT raw_json FROM sites WHERE site_id=?", (site_id,)).fetchone()
        here_now, there_now = followed(here, there, depths(json.loads(raw or "{}")), versions,
                                       counted_deleted=deleted)
    return refiled(record, there_now), here_now


def inspect_transfer(bundle, *, destination_owner=None, db_path=DB_PATH,
                     export_dir=EXPORT_DIR, _verified=None):
    """What adding this file would do. Changes nothing, not even a new database."""
    if destination_owner is not None:
        destination_owner = _identity(destination_owner)
    verified = _verified or verify_transfer(bundle)
    record, root, db_file = verified["record"], Path(export_dir).resolve(), Path(db_path).resolve()
    if destination_owner is None:
        result, message = "verified", "The file is whole."
    elif not db_file.exists():
        taken = _folder_taken(None, record, destination_owner, root)
        result, message = ("conflict", taken) if taken else ("new", "New pit.")
    else:
        with contextlib.closing(open_readonly(db_file)) as conn:
            if not {"sites", "site_revisions", "attachments", "attachment_uploads"} <= {
                    r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
                raise TransferError("The database here is not one of this CryoPit's. "
                                    "Start CryoPit once, then try again.")
            result, message = compare(conn, record, destination_owner, root)
    return _report([{
        "site_id": record["site_id"], "pit_id": record["pit_id"],
        "revision_id": record["current_revision_id"],
        "attachments": len(record["attachments"]), "photos_left_out": record["photos_left_out"],
        "bundle_id": record["bundle_id"], "bundle_sha256": verified["bundle_sha256"],
        "result": result, "message": message,
    }], destination_owner)


def _report(items, owner):
    return {"format": FORMAT, "destination_owner": owner, "items": items,
            "summary": dict(Counter(item["result"] for item in items))}


def _other_file(path: Path, digest):
    """True when something else than this photograph has its place."""
    return path.exists() and not (path.is_file() and sha256_file(path) == digest)


def _unique_attachment_filename(folders, item, reserved):
    """A name that no other photograph of the pit has, but for capitals either:
    most disks of a Mac or a PC ignore them, and one would be written over the
    other. ``folders`` are the pit's as it is called now and as it will be."""
    filename = item["filename"]
    candidate = filename
    stem, suffix = Path(filename).stem, Path(filename).suffix
    for index in range(0, 10000):
        rel = target_relpath(item["category"], item.get("top_cm"),
                             item.get("bottom_cm"), candidate)
        if rel.lower() not in reserved and not any(
                _other_file(folder / rel, item["sha256"]) for folder in folders):
            reserved.add(rel.lower())
            return candidate, rel
        candidate = f"{stem}-import-{index + 1}{suffix}"
    raise TransferError(f"Could not reserve a filename for attachment {filename!r}.")


def _prepare_attachment_plan(conn, record, root: Path, old_folder, desired):
    existing = {}
    for row in conn.execute(
        """SELECT attachment_id,category,sha256,top_cm,bottom_cm,filename
             FROM attachments WHERE site_id=?""", (record["site_id"],)
    ):
        existing[(row[1], row[2], row[3], row[4])] = (row[0], row[5])
    reserved = {
        target_relpath(r[0], r[2], r[3], r[1]).lower()
        for r in conn.execute(
            "SELECT category,filename,top_cm,bottom_cm FROM attachments WHERE site_id=?",
            (record["site_id"],),
        )
    }
    candidate_roots = []
    for folder in (old_folder, desired):
        if folder and root / folder not in candidate_roots:
            candidate_roots.append(root / folder)
    deleted = deleted_photos(conn, record["site_id"])
    items = {_attachment_key(item): item for item in record.get("attachments") or []}
    # One whose file is gone here comes back from any layer that has it in the copy.
    there = {item["sha256"]: item for item in items.values()}
    for (category, digest, top, bottom), (_id, filename) in existing.items():
        rel = target_relpath(category, top, bottom, filename)
        if digest in there and not any((base / rel).exists() for base in candidate_roots):
            items.setdefault((category, digest, top, bottom), {
                **there[digest], "category": category, "top_cm": top, "bottom_cm": bottom})
    plan = []
    for key, item in items.items():
        if key in deleted:
            continue
        if key in existing:
            attachment_id, filename = existing[key]
            rel = target_relpath(item["category"], item.get("top_cm"),
                                 item.get("bottom_cm"), filename)
            matches = False
            for base in candidate_roots:
                path = base / rel
                if not path.exists():
                    continue
                if _other_file(path, item["sha256"]):
                    raise TransferError(
                        f"A photo here was changed outside CryoPit: {filename}. "
                        "Delete it in Attachments, then try again.")
                matches = True
                break
            plan.append({"item": item, "existing_id": attachment_id,
                         "filename": filename, "relpath": rel,
                         "copy": not matches})
        else:
            filename, rel = _unique_attachment_filename(candidate_roots, item, reserved)
            plan.append({"item": item, "existing_id": None,
                         "filename": filename, "relpath": rel, "copy": True})
    return plan


def _insert_revision_chain(conn, record, bundle_id):
    """The pit's versions, in the order the record has them. One that is here
    keeps its row. After someone chose between two versions (settled()), those of
    both sides are in one line, and one here can have another place in it."""
    site_id = record["site_id"]
    here = {rid: tuple(row) for rid, *row in conn.execute(
        """SELECT revision_id,record_hash,revision_number,parent_revision_id
             FROM site_revisions WHERE site_id=?""", (site_id,))}
    there = {r["revision_id"]: (r["record_hash"], r["revision_number"], r["parent_revision_id"])
             for r in record["revisions"]}
    if any(here[rid][0] != there[rid][0] for rid in here.keys() & there.keys()) or conn.execute(
            f"""SELECT 1 FROM site_revisions WHERE site_id<>? AND revision_id IN
                ({','.join('?' * len(there))})""", (site_id, *there)).fetchone():
        raise TransferError("A version of it already identifies another one here.")
    moved = any(here[rid] != there[rid] for rid in here.keys() & there.keys())
    if moved:       # out of the way first: each place is taken once
        if here.keys() - there.keys():
            raise TransferError("The copy does not have every version that is here.")
        conn.execute("""UPDATE site_revisions SET revision_number=-revision_number,
                               parent_revision_id=NULL WHERE site_id=?""", (site_id,))
    for revision in record["revisions"]:
        rid, number, parent = (revision[k] for k in
                               ("revision_id", "revision_number", "parent_revision_id"))
        if rid in here:
            if moved:
                conn.execute("""UPDATE site_revisions SET revision_number=?,parent_revision_id=?
                                 WHERE revision_id=?""", (number, parent, rid))
            continue
        conn.execute(
            """INSERT INTO site_revisions
               (revision_id,site_id,parent_revision_id,revision_number,
                payload_version,record_hash,raw_json,source_installation_id,
                source_owner,created_at,imported_at,import_bundle_id)
               VALUES (?,?,?,?,?,?,?,?,?,?,datetime('now'),?)""",
            (rid, site_id, parent, number, revision["payload_version"], revision["record_hash"],
             canonical_json(revision["payload"]),
             revision["source_installation_id"], revision["source_owner"],
             revision.get("created_at"), bundle_id),
        )


_SETTLED = uuid.UUID("6d1f0a52-3f0e-4b8e-9b6e-1c1a7f0b3a57")


def settled(ours, record, keep, installation_id):
    """The record of a pit that was changed here and in the copy, once someone
    said which version counts: ``keep`` is "here" or "there". It has the versions
    of both sides, and at the end the chosen one again.

    That last one gets its identity from the two and the choice. So two people
    who choose alike, each on their own computer, agree from then on, and two who
    choose differently are asked once more."""
    theirs, known = record["revisions"], {r["revision_id"] for r in ours}
    chosen = (ours if keep == "here" else theirs)[-1]
    name = "\n".join([*sorted((ours[-1]["revision_id"], theirs[-1]["revision_id"])),
                      chosen["record_hash"]])
    line = [*ours, *(r for r in theirs if r["revision_id"] not in known), {
        **chosen, "revision_id": str(uuid.uuid5(_SETTLED, name)),
        "source_installation_id": installation_id,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")}]
    before, revisions = None, []
    for number, revision in enumerate(line, 1):
        revisions.append({**revision, "revision_number": number, "parent_revision_id": before})
        before = revision["revision_id"]
    return {**record, "revisions": revisions, "current_revision_id": before}


def _upsert_record(conn, record, owner, desired, bundle_id):
    site_id = record["site_id"]
    payload = record["revisions"][-1]["payload"]
    raw_json = canonical_json(payload)
    m = payload.get("meta") or {}
    camp_name = campaign_for(m)
    conn.execute("INSERT OR IGNORE INTO campaigns(name) VALUES(?)", (camp_name,))
    campaign_id = conn.execute("SELECT campaign_id FROM campaigns WHERE name=?",
                               (camp_name,)).fetchone()[0]
    values = _site_values(payload, owner, raw_json, campaign_id)
    row = conn.execute("SELECT export_folder FROM sites WHERE site_id=?", (site_id,)).fetchone()
    if row:
        assignments = ", ".join(f'"{c}"=?' for c in values)
        conn.execute(
            f"UPDATE sites SET {assignments}, current_revision_id=?, "
            "pending_export_folder=?, updated_at=datetime('now') WHERE site_id=?",
            [*values.values(), record["current_revision_id"], desired, site_id],
        )
        for table in ("site_observers", "site_instruments", "layers",
                      "ssa_calibration", "swe_samples"):
            conn.execute(f"DELETE FROM {table} WHERE site_id=?", (site_id,))
    else:
        cols = ["site_id", *values.keys(), "current_revision_id",
                "export_folder", "pending_export_folder"]
        conn.execute(
            f"INSERT INTO sites ({','.join(chr(34)+c+chr(34) for c in cols)}) "
            f"VALUES ({','.join('?' for _ in cols)})",
            [site_id, *values.values(), record["current_revision_id"], None, desired],
        )
    _insert_revision_chain(conn, record, bundle_id)
    conn.execute("UPDATE sites SET current_revision_id=? WHERE site_id=?",
                 (record["current_revision_id"], site_id))
    _write_children(conn, payload, site_id)


def _upsert_attachments(conn, record, attachment_plan):
    site_id = record["site_id"]
    key_to_id = {}
    for entry in attachment_plan:
        item = entry["item"]
        key = _attachment_key(item)
        if entry["existing_id"] is not None:
            key_to_id[key] = entry["existing_id"]
            if entry["copy"]:   # its file was missing here, and comes back
                conn.execute("UPDATE attachments SET storage_status='stored',storage_error=NULL "
                             "WHERE attachment_id=?", (entry["existing_id"],))
            continue
        cur = conn.execute(
            """INSERT INTO attachments
               (site_id,category,filename,sha256,top_cm,bottom_cm,uploaded_at,
                storage_status,storage_error,pending_delete,trash_relpath)
               VALUES (?,?,?,?,?,?,COALESCE(?,datetime('now')),'stored',NULL,0,NULL)""",
            (site_id, item["category"], entry["filename"], item["sha256"],
             item.get("top_cm"), item.get("bottom_cm"), item.get("uploaded_at")),
        )
        key_to_id[key] = cur.lastrowid
        entry["attachment_id"] = cur.lastrowid

    for upload in record.get("attachment_uploads") or []:
        key = tuple(upload.get("attachment_key") or [])
        attachment_id, status = key_to_id.get(key), upload["status"]
        if status == "stored" and attachment_id is None:
            status = "cancelled"            # it was deleted here (deleted_photos)
        digest = key[1] if key else None
        existing = conn.execute(
            "SELECT site_id,status FROM attachment_uploads WHERE queue_id=?",
            (upload["queue_id"],),
        ).fetchone()
        if existing:
            if existing[0] != site_id:
                raise TransferError(f"Photo queue collision: {upload['queue_id']}")
            if existing[1] == "pending" and status != "pending":
                conn.execute(
                    """UPDATE attachment_uploads SET status=?,attachment_id=?,server_sha256=?,
                       last_error=?,updated_at=datetime('now') WHERE queue_id=?""",
                    (status, attachment_id, digest, upload.get("last_error"), upload["queue_id"]),
                )
            continue
        conn.execute(
            """INSERT INTO attachment_uploads
               (queue_id,site_id,category,original_filename,mime_type,size_bytes,
                client_sha256,top_cm,bottom_cm,status,attachment_id,server_sha256,
                last_error,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,COALESCE(?,datetime('now')),
                       COALESCE(?,datetime('now')))""",
            (upload["queue_id"], site_id, upload["category"],
             upload["original_filename"], upload.get("mime_type"),
             upload.get("size_bytes"), upload.get("client_sha256"),
             upload.get("top_cm"), upload.get("bottom_cm"), status,
             attachment_id, digest, upload.get("last_error"), upload.get("created_at"),
             upload.get("updated_at")),
        )


def _publish_import(conn, record, root: Path, stage: Path, old_folder, desired,
                    attachment_plan, action):
    final = root / desired
    if old_folder is None and not final.exists():      # not here before
        durable_rename(stage, final)
        return
    if old_folder is None:
        # An earlier try got as far as this folder, or the database was lost and
        # the folder was not. What is missing in it follows below.
        marker = _read_marker(final)
        if not marker or marker.get("site_id") != record["site_id"]:
            raise TransferError(f"The folder {desired} here belongs to another pit.")
    else:
        old = root / old_folder
        if old_folder != desired:
            if old.exists() and (not final.exists() or _same_folder(old, final)):
                durable_rename(old, final)
            elif not old.exists() and final.exists():
                marker = _read_marker(final)
                if marker and marker.get("site_id") != record["site_id"]:
                    raise TransferError(f"The folder {desired} here belongs to another pit.")
            elif old.exists() and final.exists():
                raise TransferError(f"Both folders are here: {old_folder} and {desired}.")
    gone = not final.is_dir()       # moved or deleted by hand: made again
    if gone:
        (final / "uploads").mkdir(parents=True)
    if gone or action != "attachments":
        _replace_generated(final, stage, "csv")
        _replace_generated(final, stage, "figures")
        durable_copy(stage / ".cryopit-archive.json", final / ".cryopit-archive.json")
    check_files(conn, record["site_id"], final)     # what is here goes where it belongs first
    for entry in attachment_plan:
        if entry["copy"] and not (final / entry["relpath"]).is_file():
            source, target = stage / entry["item"]["relpath"], final / entry["relpath"]
            if not source.is_file() or sha256_file(source) != entry["item"]["sha256"]:
                raise TransferError(f"Staged attachment is missing or damaged: {entry['item']['relpath']}")
            if _other_file(target, entry["item"]["sha256"]):    # never over another one
                raise TransferError(f"Another file has the name {target.name} here.")
            durable_copy(source, target)


def _apply(bundle, verified, item, owner, db_path, root: Path, keep):
    """Do what compare() said, and note it. Returns the item with its outcome."""
    record, import_id = verified["record"], str(uuid.uuid4())
    action, kept = item["result"], None
    if action == "both" and _same_change(record, db_path):
        keep = "here"           # there is nothing to choose
    if action == "both" and keep in ("here", "there"):
        kept, action = keep, "attachments" if keep == "here" else "fast_forward"
    if action not in ("already", "both", "conflict"):
        with scratch(root.parent) as tmp:
            unpacked = Path(tmp) / "pit"
            stage = root / IMPORT_STAGING / record["bundle_id"] / record["site_id"]
            _unpack(bundle, verified, unpacked)
            with storage_lock(root):
                if stage.exists():
                    durable_rmtree(stage)
                stage.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(unpacked, stage)
                try:
                    _take_in(record, stage, action, kept, owner, db_path, root)
                    item = {**item, "result": "imported", "was": item["result"]}
                except Exception as exc:
                    item = {**item, "result": "error",
                            "message": stop_reason(exc, root) or str(exc)}
                clear_import_staging(root, db_path)
    with contextlib.closing(get_conn(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM transfer_imports WHERE bundle_id=? AND destination_owner=?",
                     (record["bundle_id"], owner))
        conn.execute(
            """INSERT INTO transfer_imports
               (import_id,bundle_id,source_installation_id,destination_owner,bundle_sha256,
                status,summary_json,completed_at) VALUES (?,?,?,?,?,?,?,datetime('now'))""",
            (import_id, record["bundle_id"], record["source_installation_id"], owner,
             verified["bundle_sha256"],
             "complete" if item["result"] in ("imported", "already") else "partial",
             json.dumps({item["result"]: 1})))
        conn.execute(
            """INSERT INTO transfer_import_items
               (import_id,site_id,incoming_revision_id,result,message) VALUES (?,?,?,?,?)""",
            (import_id, item["site_id"], item["revision_id"], item["result"], item["message"]))
        conn.execute("COMMIT")
    return item


def _same_change(record, db_path):
    """The latest version here says what the copy's says: both typed the same."""
    with contextlib.closing(get_conn(db_path)) as conn:
        return conn.execute(
            """SELECT 1 FROM sites JOIN site_revisions r ON r.revision_id=sites.current_revision_id
                WHERE sites.site_id=? AND r.record_hash=?""",
            (record["site_id"], record["revisions"][-1]["record_hash"])).fetchone() is not None


def _unpack(bundle, verified, folder: Path):
    with zipfile.ZipFile(bundle) as zf:
        for item in verified["record"]["files"]:
            target = folder / item["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(item["path"]) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
    if sha256_file(Path(bundle)) != verified["bundle_sha256"]:
        raise TransferError("The file changed while it was read. Nothing was added.")


def _take_in(record, stage: Path, action, kept, owner, db_path, root: Path):
    """Put one unpacked pit in the database, then in exports. What stops in
    between is finished by the next try, or by Recover on Home."""
    site_id = record["site_id"]
    with contextlib.closing(get_conn(db_path)) as conn:
        row = conn.execute("SELECT export_folder,current_revision_id FROM sites WHERE site_id=?",
                           (site_id,)).fetchone()
        old_folder = row[0] if row else None
        if kept:
            if kept == "there":
                taken = _folder_taken(conn, record, owner, root, old_folder)
                if taken:
                    raise TransferError(taken)
            record = settled(_source_revisions(conn, site_id, row[1]), record, kept,
                             ensure_installation_id(conn))
        # With only photographs to add, the pit keeps its record and its name: it
        # may have been changed here since.
        payload = record["revisions"][-1]["payload"]
        desired = old_folder if action == "attachments" else derive_export_folder(payload)
        _write_marker(stage, _marker_data(site_id, desired, payload))
        sync_tree(stage)
        try:
            conn.execute("BEGIN IMMEDIATE")
            if row:
                record, moved = _filed_alike(conn, record, theirs=action != "attachments")
                refile(conn, site_id, root / (old_folder or desired),
                       lambda digest, at: moved.get(("stratigraphy", digest, *at)))
            plan = _prepare_attachment_plan(conn, record, root, old_folder, desired)
            if action == "attachments":
                conn.execute("UPDATE sites SET pending_export_folder=? WHERE site_id=?",
                             (desired, site_id))
                if kept:
                    _insert_revision_chain(conn, record, record["bundle_id"])
                    conn.execute("UPDATE sites SET current_revision_id=? WHERE site_id=?",
                                 (record["current_revision_id"], site_id))
            else:
                _upsert_record(conn, record, owner, desired, record["bundle_id"])
            _upsert_attachments(conn, record, plan)
            conn.execute("COMMIT")
            _publish_import(conn, record, root, stage, old_folder, desired, plan, action)
            conn.execute("BEGIN IMMEDIATE")
            check_files(conn, site_id, root / desired)
            conn.execute("""UPDATE sites SET export_folder=?,pending_export_folder=NULL,
                                   updated_at=datetime('now') WHERE site_id=?""", (desired, site_id))
            conn.execute("COMMIT")
        except BaseException:
            with contextlib.suppress(Exception):
                conn.execute("ROLLBACK")
            raise
    durable_rmtree(stage)


def import_transfer(bundle, *, destination_owner, db_path=DB_PATH, export_dir=EXPORT_DIR,
                    dry_run=False, keep=None):
    """Add the pit in a file. ``keep`` is the choice for one that was changed
    here and in the copy, "here" or "there"; without it such a pit stays as it is."""
    destination_owner = _identity(destination_owner)
    # Checked whole before anything here is touched, so a file that is refused
    # leaves no trace.
    verified = verify_transfer(bundle)
    root = Path(export_dir).resolve()

    def look():
        return inspect_transfer(bundle, destination_owner=destination_owner, db_path=db_path,
                                export_dir=root, _verified=verified)
    if dry_run:
        return look()
    root.mkdir(parents=True, exist_ok=True)
    with maintenance(root):
        init_db(db_path)
        [item] = look()["items"]    # only now that nothing here can change any more
        return _report([_apply(bundle, verified, item, destination_owner, db_path, root, keep)],
                       destination_owner)


def _take_all(path: Path, take, data):
    """One report on every pit in a file or a folder. What stops one pit does not
    stop the others. As with Add on Home, what a laptop deleted stays out."""
    from . import receive           # it needs this module
    if path.is_dir():
        laptops = sorted(index.parent.name for index in path.rglob(receive.INDEX))
        if len(laptops) > 1:        # each can be another person's
            raise TransferError(f"Name one laptop's folder in {path}: {', '.join(laptops[:9])}.")
    items = []
    with tempfile.TemporaryDirectory(prefix="cryopit-") as tmp:
        search = receive.look(path, Path(tmp))
        for pit in search.pits:
            try:
                items += take(pit["file"])["items"]
            except Exception as exc:
                reason = _why_not(exc, data)
                if reason is None:
                    raise
                items.append({"site_id": pit["line"]["site_id"], "pit_id": pit["line"]["pit_id"],
                              "result": "error", "message": reason})
    if not items and not search.deleted:
        raise TransferError(search.unread[0]["message"] if len(search.unread) == 1
                            else f"There are no pits from CryoPit in {path}.")
    items += [{"site_id": None, "pit_id": left["name"], "result": "error", "message": left["message"]}
              for left in search.unread]
    return {**_report(items, None), "from": str(path), "deleted_there": len(search.deleted)}


def _why_not(exc, data):
    """What to tell the person, or None for a fault in CryoPit itself."""
    return str(exc) if isinstance(exc, (TransferError, MaintenanceBusy)) else stop_reason(exc, data)


def _print_report(report):
    for item in report["items"]:
        print(f"{item['result']:>12}  {item['pit_id']}  {item['message']}")
    print("In all: " + (", ".join(f"{n} {word}" for word, n in sorted(report["summary"].items()))
                        or "no pits"))
    if report.get("deleted_there"):
        print(f"Left out, because the laptop deleted them: {report['deleted_there']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Pits as files: from this CryoPit, and into it")
    parser.add_argument("--data-dir", default=DATA_DIR,
                        help="CryoPit data folder (default: CRYOPIT_DATA_DIR, else ~/CryoPit-data)")
    sub = parser.add_subparsers(dest="command", required=True)
    what = "a pit's ZIP, a file with several, or a laptop's folder in CryoPit backup"

    exp = sub.add_parser("export", help="Write pits to a file, as Send a copy on Home does")
    exp.add_argument("--output", required=True)
    whose = exp.add_mutually_exclusive_group()
    whose.add_argument("--owner", default=DEV_USER, help="the account whose pits to write")
    whose.add_argument("--everyone", action="store_true", help="the pits of every account")
    exp.add_argument("--site-id", action="append", default=[], help="only this pit; can be repeated")
    exp.add_argument("--no-photos", action="store_true")

    inspect = sub.add_parser("inspect", help="Check a file, and say what importing it would do")
    inspect.add_argument("bundle", help=what)
    inspect.add_argument("--owner", help="the account the pits would go to")

    imp = sub.add_parser("import", help="Add the pits in a file")
    imp.add_argument("bundle", help=what)
    imp.add_argument("--owner", required=True, help="the account the pits go to")
    imp.add_argument("--dry-run", action="store_true")
    imp.add_argument("--keep", choices=("here", "there"),
                     help="which version counts of a pit that was changed here and in the file")
    for command in (inspect, imp):
        command.add_argument("--report", help="write the outcome to this file, as JSON")

    args = parser.parse_args(argv)
    data = Path(args.data_dir).expanduser().resolve()
    here = {"db_path": str(data / Path(DB_PATH).name), "export_dir": str(data / Path(EXPORT_DIR).name)}
    try:
        if args.command == "export":
            from . import send
            if not Path(here["db_path"]).is_file():
                raise TransferError(f"There are no pits in {data}. Is that the CryoPit data folder?")
            if Path(here["export_dir"]) in Path(args.output).resolve().parents:
                raise TransferError(f"Choose a place outside {here['export_dir']}.")
            made = send.write(args.output, args.site_id or None,
                              owner=send.EVERYONE if args.everyone else args.owner,
                              photos=not args.no_photos, gate=maintenance, **here)
            print(f"Created {args.output} with {len(made['pits'])} pit(s).")
            for left in made["left_out"]:
                print(f"NOT IN IT: {left['message']}", file=sys.stderr)
            return 1 if made["left_out"] else 0

        def take(bundle):
            if args.command == "inspect":
                return inspect_transfer(bundle, destination_owner=args.owner, **here)
            return import_transfer(bundle, destination_owner=args.owner, dry_run=args.dry_run,
                                   keep=args.keep, **here)
        report = _take_all(Path(args.bundle), take, data)
        if args.report:
            Path(args.report).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", "utf-8")
        _print_report(report)
        return 1 if any(k in report["summary"] for k in ("conflict", "both", "error")) else 0
    except Exception as exc:
        reason = _why_not(exc, data)
        if reason is None:
            raise
        print(f"NOT DONE: {reason}", file=sys.stderr)
        return 2
    finally:
        give_to_its_account(data)


if __name__ == "__main__":
    from cryopit.transfer import main       # not this copy of the file: send.py raises the errors of that one
    raise SystemExit(main())
