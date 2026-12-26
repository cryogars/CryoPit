"""One-way, revision-aware CryoPit field transfer bundles.

This module deliberately does not merge SQLite rows.  A bundle carries stable
UUID identities, canonical scientific JSON, revision ancestry, attachment
metadata, and checksum-verified files.  The destination rebuilds its local
normalized rows and accepts updates only when they fast-forward the revision it
already has.

CLI examples::

    python -m cryopit.transfer export --output field-day.zip
    python -m cryopit.transfer inspect field-day.zip --owner <sso-subject>
    python -m cryopit.transfer import field-day.zip --owner <sso-subject> --dry-run
    python -m cryopit.transfer import field-day.zip --owner <sso-subject>
    python -m cryopit.transfer import "CryoPit backup/Ben's laptop" --owner <sso-subject>
"""
from __future__ import annotations

import argparse
import contextlib
import json
import shutil
import sys
import tempfile
import uuid
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from . import __version__
from .archive_lifecycle import (_read_marker, _replace_generated, derive_export_folder,
                                payload_digest)
from .attachment_limits import ATTACH_CATEGORIES, ATTACH_PIT_LIMITS, ATTACH_TOTAL, STRAT_PER_LAYER
from .attachment_storage import (IMPORT_STAGING, check_files, clear_import_staging,
                                 target_relpath)
from .auth import normalize_identity
from .config import DATA_DIR, DB_PATH, DEV_USER, EXPORT_DIR, campaign_for
from .db import get_conn, init_db, open_readonly
from .fileutil import (DAMAGED, add_to_zip, is_desktop_file, sha256_file, stop_reason,
                       zip_member_digest)
from .repository import _site_values, _validate_payload, _write_children
from .revisions import PAYLOAD_VERSION, canonical_json, ensure_installation_id, record_hash
from .storage_lifecycle import (MaintenanceBusy, durable_copy, durable_rename, durable_replace,
                                durable_rmtree, ensure_directory, fsync_file, maintenance,
                                scratch, scratch_file, storage_lock, sync_tree)

FORMAT = "cryopit-transfer-v1"
MANIFEST = "manifest.json"
MAX_MEMBERS = 200_000
MAX_UNCOMPRESSED = 50 * 1024 * 1024 * 1024


class TransferError(RuntimeError):
    pass


def _safe_member(info: zipfile.ZipInfo) -> bool:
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
        raise TransferError("Transfer bundle contains too many files.")
    total = 0
    seen = set()
    for info in infos:
        if not _safe_member(info):
            raise TransferError(f"Unsafe transfer member: {info.filename!r}")
        if info.filename in seen:
            raise TransferError(f"Duplicate transfer member: {info.filename}")
        seen.add(info.filename)
        total += info.file_size
        if total > MAX_UNCOMPRESSED:
            raise TransferError("Transfer bundle expands beyond the supported size limit.")
        yield info


def _attachment_key(item):
    return (
        item["category"], item["sha256"],
        item.get("top_cm"), item.get("bottom_cm"),
    )


def _bundle_capacity_error(record):
    """Validate one bundle's stored plus pending attachment inventory."""
    stored = list(record.get("attachments") or [])
    pending = [
        {
            "category": upload.get("category"),
            "top_cm": upload.get("top_cm"),
            "bottom_cm": upload.get("bottom_cm"),
            "filename": upload.get("original_filename"),
            "mime_type": upload.get("mime_type"),
        }
        for upload in (record.get("attachment_uploads") or [])
        if upload.get("status") == "pending"
    ]
    items = stored + pending
    if len(items) > ATTACH_TOTAL:
        return f"Attachment manifest exceeds the {ATTACH_TOTAL}-file pit limit."
    for category, limit in ATTACH_PIT_LIMITS.items():
        count = sum(1 for item in items if item.get("category") == category)
        if count > limit:
            return f"Attachment manifest exceeds the {limit}-file {category} limit."
    intervals = Counter(
        (item.get("top_cm"), item.get("bottom_cm"))
        for item in items if item.get("category") == "stratigraphy"
    )
    for interval, count in intervals.items():
        if count > STRAT_PER_LAYER:
            return (f"Attachment manifest exceeds the {STRAT_PER_LAYER}-file "
                    f"stratigraphy limit for interval {interval}.")
    sheets = [item for item in items if item.get("category") == "sheet"]
    pdfs = [item for item in sheets if
            item.get("mime_type") == "application/pdf" or
            str(item.get("filename") or "").lower().endswith(".pdf")]
    if pdfs and len(sheets) > 1:
        return "Attachment manifest mixes a pit-sheet PDF with other sheet files."
    return None


# Starting clears what a crash or a power cut left half done.
_REOPEN = "Close CryoPit and open it again."
_ARCHIVE_AGAIN = "Open the pit and archive it again."


def _source_attachment_rows(conn, site_id, folder: Path, replaces):
    """The pit's photographs, and each one's key by its row number: None for one
    that is left out because its file is gone (``replaces``: create_transfer)."""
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
            if _attachment_key(item) in replaces:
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


def create_transfer(output, *, db_path=DB_PATH, export_dir=EXPORT_DIR,
                    owner=DEV_USER, site_ids=None, gate=maintenance, replaces=None):
    """Create one checksum-verified field-to-central transfer ZIP.

    ``gate`` keeps the changes of a CryoPit that is open out meanwhile. That
    CryoPit's own backup folder needs no gate: the storage lock is enough.

    ``replaces``: the photographs in the older copy of a pit that this one will
    replace. A photograph whose file is gone here is then left out, so that it
    does not keep the rest of its pit out of the backup. But when the older copy
    has it, that copy must stay, and so it is without ``replaces``."""
    output = Path(output).resolve()
    export_dir = Path(export_dir).resolve()
    db_path = Path(db_path).resolve()
    try:
        owner = normalize_identity(owner)
    except ValueError as exc:
        raise TransferError("A valid source owner is required for transfer export.") from exc
    export_dir.mkdir(parents=True, exist_ok=True)
    try:
        output.relative_to(export_dir)
    except ValueError:
        pass
    else:
        raise TransferError(f"Write transfer bundles outside {export_dir}.")

    pit_ids = {}
    try:
        with scratch(export_dir.parent) as tmp:
            stage = Path(tmp)
            with gate(export_dir), storage_lock(export_dir):
                init_db(db_path)
                with contextlib.closing(get_conn(db_path)) as conn:
                    installation_id = ensure_installation_id(conn)
                    sites = _wanted_sites(conn, owner, site_ids)
                    pit_ids = {row[0]: row[1] for row in sites}
                    pits = [_stage_pit(conn, row, export_dir, stage, owner, installation_id, replaces)
                            for row in sites]
            return _write_bundle(stage, output, {
                "format": FORMAT, "bundle_id": str(uuid.uuid4()),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "cryopit_version": __version__,
                "source_installation_id": installation_id,
                "source_owner": owner, "payload_version": PAYLOAD_VERSION,
                "pits": pits,
            })
    except TransferError as exc:
        text = str(exc)
        for site_id, pit_id in pit_ids.items():     # people know a pit by its Pit ID
            text = text.replace(f"Pit {site_id}", pit_id)
        raise TransferError(text) from exc


def _wanted_sites(conn, owner, site_ids):
    params = [owner]
    sql = """SELECT site_id,pit_id,raw_json,current_revision_id,export_folder,
                    pending_export_folder,created_at,updated_at
               FROM sites WHERE owner=?"""
    try:
        wanted = [str(uuid.UUID(str(x))) for x in (site_ids or [])]
    except (ValueError, TypeError, AttributeError) as exc:
        raise TransferError("Every --site-id must be a valid UUID.") from exc
    if wanted:
        sql += " AND site_id IN (%s)" % ",".join("?" for _ in wanted)
        params.extend(wanted)
    sites = conn.execute(sql + " ORDER BY date,pit_id", params).fetchall()
    if wanted and len(sites) != len(set(wanted)):
        missing = sorted(set(wanted) - {r[0] for r in sites})
        raise TransferError("Requested pits were not found for this owner: " + ", ".join(missing))
    if not sites:
        raise TransferError(f"No archived pits found for owner {owner!r}.")
    return sites


def _stage_pit(conn, row, export_dir: Path, stage: Path, owner, installation_id, replaces):
    """Check one pit, copy its record and folder to stage, and return its line
    in the manifest."""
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
    attachments, attachment_by_id = _source_attachment_rows(conn, site_id, folder, replaces)
    uploads = _source_upload_rows(conn, site_id, attachment_by_id)
    revisions = _source_revisions(conn, site_id, current_revision_id)
    if canonical_json(revisions[-1]["payload"]) != canonical_json(payload):
        raise TransferError(f"Pit {site_id} raw JSON differs from its current revision.")

    prefix = f"pits/{site_id}/folder"
    _copy_folder(folder, stage / prefix, {item["relpath"] for item in attachments})
    record = {
        "format": "cryopit-pit-transfer-v1",
        "site_id": site_id, "pit_id": pit_id,
        "source_owner": owner, "source_installation_id": installation_id,
        "export_folder": export_folder,
        "created_at": created_at, "updated_at": updated_at,
        "current_revision_id": current_revision_id,
        "revisions": revisions,
        "attachments": attachments,
        "attachment_uploads": uploads,
        "folder_prefix": prefix,
    }
    record_path = f"pits/{site_id}/record.json"
    (stage / record_path).write_text(json.dumps(record, indent=2, sort_keys=True,
                                                ensure_ascii=False) + "\n", "utf-8")
    return {
        "site_id": site_id, "pit_id": pit_id,
        "current_revision_id": current_revision_id,
        "record_hash": revisions[-1]["record_hash"],
        "record_path": record_path,
        "folder_prefix": prefix,
        "attachments": len(attachments),
        "pending_uploads": sum(1 for u in uploads if u["status"] == "pending"),
    }


def _copy_folder(folder: Path, target: Path, photos):
    """The pit's folder, without what is not the pit's: a file put in uploads by
    hand, which CryoPit does not know, and what is hidden, such as one it set
    aside or another program's own. They stay where they are, and no longer keep
    the whole pit out of the backup. What CryoPit itself has not finished is in
    the database, and was refused before this."""
    def others(where, names):
        inside = Path(where).relative_to(folder)
        for name in names:
            path, rel = Path(where) / name, (inside / name).as_posix()
            if (path.is_symlink() or is_desktop_file(name)
                    or (name.startswith(".") and rel != ".cryopit-archive.json")
                    or (rel.startswith("uploads/") and path.is_file() and rel not in photos)):
                yield name
    shutil.copytree(folder, target, ignore=lambda where, names: list(others(where, names)))


def _write_bundle(stage: Path, output: Path, manifest):
    files = []
    for path in sorted(stage.rglob("*")):
        if path.is_symlink():
            raise TransferError(f"Symlinks are not supported in transfer bundles: {path}")
        if path.is_file():
            files.append({"path": path.relative_to(stage).as_posix(),
                          "size": path.stat().st_size, "sha256": sha256_file(path)})
    manifest = {**manifest, "files": files}
    temp_output = scratch_file(output.parent, ".zip")
    try:
        with zipfile.ZipFile(temp_output, "w", compression=zipfile.ZIP_DEFLATED,
                             compresslevel=6, allowZip64=True) as zf:
            for item in files:
                add_to_zip(zf, stage / item["path"], item["path"])
            zf.writestr(MANIFEST, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        fsync_file(temp_output)
        # Read it back before giving it its name: this finds rows that do not
        # agree with each other as well as a ZIP that did not come out right.
        verify_transfer(temp_output)
        durable_replace(temp_output, output)
    finally:
        temp_output.unlink(missing_ok=True)
    return manifest


def verify_transfer(bundle):
    """Validate ZIP structure, every checksum, revision ancestry and payload."""
    try:
        return _verify(bundle)
    except DAMAGED:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError) as exc:
        # The checksums are right, so whatever wrote this was not CryoPit.
        raise TransferError("This ZIP was changed after CryoPit made it. Copy it again from "
                            "where it was made.") from exc


def _verify(bundle):
    bundle = Path(bundle)
    if not bundle.is_file():
        raise TransferError(f"Transfer bundle does not exist: {bundle}")
    records = {}
    with zipfile.ZipFile(bundle) as zf:
        members = list(_zip_members(zf))
        try:
            manifest = json.loads(zf.read(MANIFEST))
        except KeyError as exc:
            raise TransferError("This ZIP is not a CryoPit transfer file.") from exc
        except (ValueError, json.JSONDecodeError) as exc:
            raise TransferError("Transfer manifest is invalid JSON.") from exc
        if manifest.get("format") != FORMAT:
            raise TransferError("Unsupported CryoPit transfer format.")
        try:
            str(uuid.UUID(manifest["bundle_id"]))
            str(uuid.UUID(manifest["source_installation_id"]))
            manifest_owner = normalize_identity(manifest["source_owner"])
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise TransferError("Transfer manifest has invalid bundle, installation, or owner identity.") from exc
        if manifest_owner != manifest.get("source_owner"):
            raise TransferError("Transfer manifest source owner is not canonical.")
        if manifest.get("payload_version") != PAYLOAD_VERSION:
            raise TransferError("Transfer manifest uses an unsupported payload version.")
        files = manifest.get("files")
        pits = manifest.get("pits")
        if not isinstance(files, list) or not isinstance(pits, list) or not pits:
            raise TransferError("Transfer manifest files and pits must be non-empty lists.")
        declared = {}
        for item in files:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                raise TransferError("Transfer file manifest contains an invalid entry.")
            if item["path"] in declared:
                raise TransferError(f"Transfer file manifest repeats {item['path']}.")
            declared[item["path"]] = item
        actual = {i.filename for i in members if not i.is_dir()}
        if actual != set(declared) | {MANIFEST}:
            raise TransferError("Transfer contains undeclared or missing files.")
        for name, item in declared.items():
            info = zf.getinfo(name)
            size, digest = zip_member_digest(zf, info)
            if size != item.get("size") or digest != item.get("sha256"):
                raise TransferError(f"Transfer checksum mismatch: {name}")

        seen_sites = set()
        seen_pit_ids = set()
        seen_export_folders = set()
        seen_revision_ids = set()
        seen_queue_ids = set()
        for summary in pits:
            if not isinstance(summary, dict):
                raise TransferError("Transfer pit summary must be an object.")
            try:
                site_id = str(uuid.UUID(summary["site_id"]))
            except (KeyError, ValueError, TypeError, AttributeError) as exc:
                raise TransferError("Transfer contains an invalid site_id.") from exc
            if site_id in seen_sites:
                raise TransferError(f"Transfer repeats site_id {site_id}.")
            seen_sites.add(site_id)
            record_path = summary.get("record_path")
            expected_record_path = f"pits/{site_id}/record.json"
            if record_path != expected_record_path or record_path not in declared:
                raise TransferError(f"Transfer record is missing or misplaced for site {site_id}.")
            try:
                record = json.loads(zf.read(record_path))
            except (ValueError, json.JSONDecodeError) as exc:
                raise TransferError(f"Pit record is invalid JSON: {record_path}") from exc
            if record.get("format") != "cryopit-pit-transfer-v1" or record.get("site_id") != site_id:
                raise TransferError(f"Pit record identity mismatch: {record_path}")
            revisions = record.get("revisions")
            if not isinstance(revisions, list) or not revisions:
                raise TransferError(f"Pit {site_id} has no revision chain.")
            previous = None
            seen_revisions = set()
            for index, revision in enumerate(revisions, 1):
                try:
                    rid = str(uuid.UUID(revision["revision_id"]))
                    parent = revision.get("parent_revision_id")
                    if parent is not None:
                        parent = str(uuid.UUID(parent))
                except (KeyError, ValueError, TypeError, AttributeError) as exc:
                    raise TransferError(f"Pit {site_id} has an invalid revision identity.") from exc
                if rid in seen_revisions or rid in seen_revision_ids or \
                        revision.get("revision_number") != index or parent != previous:
                    raise TransferError(f"Pit {site_id} revision chain is not continuous or globally unique.")
                if revision.get("payload_version") != PAYLOAD_VERSION:
                    raise TransferError(f"Pit {site_id} uses unsupported payload version.")
                payload = revision.get("payload")
                if not isinstance(payload, dict) or record_hash(payload) != revision.get("record_hash"):
                    raise TransferError(f"Pit {site_id} revision {rid} failed its record hash.")
                try:
                    str(uuid.UUID(revision["source_installation_id"]))
                    revision_owner = normalize_identity(revision["source_owner"])
                except (KeyError, ValueError, TypeError, AttributeError) as exc:
                    raise TransferError(
                        f"Pit {site_id} revision {rid} has invalid source provenance."
                    ) from exc
                if revision_owner != revision.get("source_owner"):
                    raise TransferError(
                        f"Pit {site_id} revision {rid} has a non-canonical source owner."
                    )
                seen_revisions.add(rid)
                seen_revision_ids.add(rid)
                previous = rid
            if record.get("current_revision_id") != revisions[-1]["revision_id"]:
                raise TransferError(f"Pit {site_id} current revision is not the chain tip.")
            if (summary.get("current_revision_id") != record["current_revision_id"] or
                    summary.get("record_hash") != revisions[-1]["record_hash"]):
                raise TransferError(f"Pit {site_id} summary does not match its current revision.")
            if (record.get("source_owner") != manifest.get("source_owner") or
                    record.get("source_installation_id") != manifest.get("source_installation_id")):
                raise TransferError(f"Pit {site_id} source provenance does not match the bundle.")
            payload = revisions[-1]["payload"]
            payload_pit_id = (payload.get("meta") or {}).get("pit_id")
            if not payload_pit_id or record.get("pit_id") != payload_pit_id or \
                    summary.get("pit_id") != payload_pit_id:
                raise TransferError(f"Pit {site_id} human Pit ID is inconsistent across the bundle.")
            if payload_pit_id in seen_pit_ids:
                raise TransferError(f"Transfer repeats human Pit ID {payload_pit_id!r}.")
            seen_pit_ids.add(payload_pit_id)
            err = _validate_payload(payload)
            if err:
                raise TransferError(f"Pit {site_id} failed current validation: {err}")
            desired = derive_export_folder(payload)
            if desired in seen_export_folders:
                raise TransferError(f"Transfer repeats derived export folder {desired!r}.")
            seen_export_folders.add(desired)
            if record.get("export_folder") != desired:
                raise TransferError(f"Pit {site_id} transfer folder does not match its payload.")
            prefix = record.get("folder_prefix")
            expected_prefix = f"pits/{site_id}/folder"
            if prefix != expected_prefix or prefix != summary.get("folder_prefix"):
                raise TransferError(f"Pit {site_id} folder prefix mismatch.")
            marker_path = f"{prefix}/.cryopit-archive.json"
            if marker_path not in declared:
                raise TransferError(f"Pit {site_id} archive marker is missing.")
            try:
                marker = json.loads(zf.read(marker_path))
            except (ValueError, json.JSONDecodeError) as exc:
                raise TransferError(f"Pit {site_id} archive marker is invalid JSON.") from exc
            if marker.get("site_id") != site_id or marker.get("payload_sha256") != payload_digest(payload):
                raise TransferError(f"Pit {site_id} archive marker does not match its payload.")
            folder_files = {name for name in declared if name.startswith(prefix + "/")}
            if not any(name.startswith(prefix + "/csv/") for name in folder_files) or \
                    not any(name.startswith(prefix + "/figures/") for name in folder_files):
                raise TransferError(f"Pit {site_id} archive lacks generated CSV or figure files.")
            hidden = [name for name in folder_files
                      if any(part.startswith(".") for part in PurePosixPath(name).parts[len(PurePosixPath(prefix).parts):])
                      and name != marker_path]
            if hidden:
                raise TransferError(f"Pit {site_id} contains unsupported hidden storage state.")
            attachment_keys = set()
            attachment_paths = set()
            attachments = record.get("attachments") or []
            if not isinstance(attachments, list) or summary.get("attachments") != len(attachments):
                raise TransferError(f"Pit {site_id} attachment summary is inconsistent.")
            for item in attachments:
                if not isinstance(item, dict) or item.get("category") not in ATTACH_CATEGORIES:
                    raise TransferError(f"Pit {site_id} has invalid attachment metadata.")
                digest = item.get("sha256")
                if not isinstance(digest, str) or len(digest) != 64 or \
                        any(ch not in "0123456789abcdef" for ch in digest.lower()):
                    raise TransferError(f"Pit {site_id} has an invalid attachment checksum.")
                key = _attachment_key(item)
                if key in attachment_keys:
                    raise TransferError(f"Pit {site_id} repeats an attachment identity.")
                attachment_keys.add(key)
                rel = item.get("relpath")
                if rel != target_relpath(item.get("category"), item.get("top_cm"),
                                         item.get("bottom_cm"), item.get("filename")):
                    raise TransferError(f"Pit {site_id} attachment path is inconsistent.")
                full = f"{prefix}/{rel}"
                if full not in declared or declared[full]["sha256"] != item.get("sha256"):
                    raise TransferError(f"Pit {site_id} attachment bytes are missing or mismatched: {rel}")
                attachment_paths.add(rel)
            expected_upload_paths = {f"{prefix}/{rel}" for rel in attachment_paths}
            actual_upload_paths = {name for name in folder_files
                                   if name.startswith(prefix + "/uploads/")}
            if actual_upload_paths != expected_upload_paths:
                raise TransferError(f"Pit {site_id} upload folder does not match its attachment manifest.")
            uploads = record.get("attachment_uploads") or []
            if not isinstance(uploads, list):
                raise TransferError(f"Pit {site_id} upload manifest must be a list.")
            pending_count = 0
            for upload in uploads:
                if not isinstance(upload, dict):
                    raise TransferError(f"Pit {site_id} has invalid upload metadata.")
                try:
                    queue_id = str(uuid.UUID(upload["queue_id"]))
                except (KeyError, ValueError, TypeError, AttributeError) as exc:
                    raise TransferError(f"Pit {site_id} has an invalid upload queue ID.") from exc
                if queue_id in seen_queue_ids:
                    raise TransferError(f"Transfer repeats upload queue ID {queue_id}.")
                seen_queue_ids.add(queue_id)
                if upload.get("status") == "stored":
                    key = tuple(upload.get("attachment_key") or [])
                    if key not in attachment_keys:
                        raise TransferError(f"Pit {site_id} stored upload has no attachment identity.")
                elif upload.get("status") not in {"pending", "cancelled"}:
                    raise TransferError(f"Pit {site_id} has an invalid upload status.")
                if upload.get("status") == "pending":
                    pending_count += 1
            if summary.get("pending_uploads") != pending_count:
                raise TransferError(f"Pit {site_id} pending-upload summary is inconsistent.")
            capacity_error = _bundle_capacity_error(record)
            if capacity_error:
                raise TransferError(f"Pit {site_id}: {capacity_error}")
            records[site_id] = record
        allowed = set()
        for site_id, record in records.items():
            allowed.add(f"pits/{site_id}/record.json")
            prefix = record["folder_prefix"] + "/"
            allowed.update(name for name in declared if name.startswith(prefix))
        unsupported = set(declared) - allowed
        if unsupported:
            raise TransferError(
                "Transfer contains files outside its declared pit records: "
                + ", ".join(sorted(unsupported)[:3])
            )
    return {"manifest": manifest, "records": records,
            "bundle_sha256": sha256_file(bundle)}


def _attachments_here(conn, site_id, folder: Path):
    """The attachments a pit has here, files included. One whose file went
    missing does not count, so importing again brings it back."""
    return {
        (category, digest, top, bottom)
        for category, digest, top, bottom, filename in conn.execute(
            "SELECT category,sha256,top_cm,bottom_cm,filename FROM attachments WHERE site_id=?",
            (site_id,))
        if (folder / target_relpath(category, top, bottom, filename)).is_file()
    }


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


def _capacity_error(conn, record, deleted):
    """Return a merge-capacity conflict without changing destination state."""
    site_id = record["site_id"]
    stored = [
        {"category": r[0], "sha256": r[1], "top_cm": r[2],
         "bottom_cm": r[3], "filename": r[4]}
        for r in conn.execute(
            "SELECT category,sha256,top_cm,bottom_cm,filename FROM attachments WHERE site_id=?",
            (site_id,),
        )
    ]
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

    too_many = "With the laptop's photographs this pit would have more than"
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
    sheet_pdfs = [item for item in sheets if
                  item.get("mime_type") == "application/pdf" or
                  str(item.get("filename") or "").lower().endswith(".pdf")]
    if sheet_pdfs and len(sheets) > 1:
        return "With the laptop's pit sheet this pit would have a PDF and another sheet too."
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
    """What adding this pit would do here, in one word and one sentence.

    ``record`` is a pit in a verified transfer file, or its line in a backup
    folder's index (backup_folder.py): the same names without the contents."""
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

    # The laptop's version is the one here, or one this pit had before it was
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

    deleted = deleted_photos(conn, site_id)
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
                destination_key = tuple(destination_upload[1:])
                incoming_key = tuple(upload.get("attachment_key") or [])
                if destination_key != incoming_key:
                    return "conflict", (
                        f"Photo queue ID {upload['queue_id']} identifies different stored content."
                    )
            continue
        # Stored or cancelled, it is settled here: a photograph that is still
        # expected there, or was deleted there, changes nothing. One that was
        # deleted here stays deleted (deleted_photos).
        if destination_status == "pending":
            has_upload_updates = True

    capacity_error = _capacity_error(conn, record, deleted)
    if capacity_error:
        return "conflict", capacity_error

    if pending:
        if pending == desired and destination_revision == tip:
            return "resume", "An earlier import stopped halfway."
        return "conflict", ("This pit is not finished here. Recover it on Home, under Needs "
                            "attention, then try again.")

    changed_here = known and destination_revision != tip
    if not (export_dir / (export_folder or desired)).is_dir():      # moved or deleted by hand
        if changed_here:
            return "conflict", ("Its folder is not in exports here any more. Open the pit, press "
                                "Archive Changes, then try again.")
        if destination_revision == tip:
            return "attachments", "Its folder is not in exports here any more, and comes back."
    if destination_revision == tip or changed_here:
        incoming = {_attachment_key(a) for a in record.get("attachments") or []} - deleted
        if incoming - _attachments_here(conn, site_id, export_dir / export_folder) or has_upload_updates:
            return "attachments", "The laptop has more photographs."
        return "already", ("Already imported, and changed here since." if changed_here
                           else "Already imported.")
    if destination_revision in [r["revision_id"] for r in record["revisions"][:-1]]:
        taken = _folder_taken(conn, record, owner, export_dir, export_folder)
        return ("conflict", taken) if taken else ("fast_forward", "Changed on the laptop since.")
    return "conflict", "Changed both here and on the laptop."


def inspect_transfer(bundle, *, destination_owner=None, db_path=DB_PATH,
                     export_dir=EXPORT_DIR, _verified=None):
    if destination_owner is not None:
        try:
            destination_owner = normalize_identity(destination_owner)
        except ValueError as exc:
            raise TransferError(
                "A valid trusted destination owner is required for classification."
            ) from exc
    verified = _verified or verify_transfer(bundle)
    report = {
        "format": FORMAT,
        "bundle_id": verified["manifest"]["bundle_id"],
        "source_installation_id": verified["manifest"]["source_installation_id"],
        "source_owner": verified["manifest"].get("source_owner"),
        "bundle_sha256": verified["bundle_sha256"],
        "destination_owner": destination_owner,
        "items": [],
    }
    root = Path(export_dir).resolve()
    db_file = Path(db_path).resolve()
    conn = None
    if destination_owner is not None and db_file.exists():
        conn = open_readonly(db_file)
    try:
        if conn is not None and not {"sites", "site_revisions", "attachments", "attachment_uploads"} <= {
                r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
            raise TransferError("The database here is not one of this CryoPit's. "
                                "Start CryoPit once, then import again.")
        for site_id, record in verified["records"].items():
            if destination_owner is None:
                result, message = "verified", "Bundle entry is internally valid."
            elif conn is not None:
                result, message = compare(conn, record, destination_owner, root)
            else:
                # A dry run into a new CryoPit creates nothing, not even a database.
                taken = _folder_taken(None, record, destination_owner, root)
                result, message = ("conflict", taken) if taken else ("new", "New pit.")
            report["items"].append({
                "site_id": site_id, "pit_id": record.get("pit_id"),
                "revision_id": record["current_revision_id"],
                "revision_number": record["revisions"][-1]["revision_number"],
                "attachments": len(record.get("attachments") or []),
                "result": result, "message": message,
            })
    finally:
        if conn is not None:
            conn.close()
    report["summary"] = dict(Counter(item["result"] for item in report["items"]))
    return report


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
    plan = []
    for item in record.get("attachments") or []:
        key = _attachment_key(item)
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
    for revision in record["revisions"]:
        existing = conn.execute(
            "SELECT site_id,record_hash FROM site_revisions WHERE revision_id=?",
            (revision["revision_id"],),
        ).fetchone()
        if existing:
            if existing != (record["site_id"], revision["record_hash"]):
                raise TransferError(f"Revision collision: {revision['revision_id']}")
            continue
        conn.execute(
            """INSERT INTO site_revisions
               (revision_id,site_id,parent_revision_id,revision_number,
                payload_version,record_hash,raw_json,source_installation_id,
                source_owner,created_at,imported_at,import_bundle_id)
               VALUES (?,?,?,?,?,?,?,?,?,?,datetime('now'),?)""",
            (revision["revision_id"], record["site_id"],
             revision.get("parent_revision_id"), revision["revision_number"],
             revision["payload_version"], revision["record_hash"],
             canonical_json(revision["payload"]),
             revision["source_installation_id"], revision["source_owner"],
             revision.get("created_at"), bundle_id),
        )


def _upsert_import_db(conn, record, owner, desired, bundle_id, attachment_plan):
    _upsert_record(conn, record, owner, desired, bundle_id)
    _upsert_attachments(conn, record, attachment_plan)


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


def _publish_import(record, root: Path, stage: Path, old_folder, desired,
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
    for entry in attachment_plan:
        if entry["copy"]:
            source, target = stage / entry["item"]["relpath"], final / entry["relpath"]
            if not source.is_file() or sha256_file(source) != entry["item"]["sha256"]:
                raise TransferError(f"Staged attachment is missing or damaged: {entry['item']['relpath']}")
            if _other_file(target, entry["item"]["sha256"]):    # never over another one
                raise TransferError(f"Another file has the name {target.name} here.")
            durable_copy(source, target)


def _write_json_durable(path: Path, data):
    ensure_directory(path.parent)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temp.write_text(json.dumps(data, indent=2, sort_keys=True,
                                   ensure_ascii=False) + "\n", "utf-8")
        fsync_file(temp)
        durable_replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _quarantine_item(root: Path, verified, extracted: Path, item):
    """Persist a small review record, never a second copy of the large photos."""
    bundle_id = verified["manifest"]["bundle_id"]
    site_id = item["site_id"]
    qdir = root / ".transfer-conflicts" / bundle_id / site_id
    ensure_directory(qdir)
    record_source = extracted / f"pits/{site_id}/record.json"
    if record_source.is_file():
        durable_copy(record_source, qdir / "record.json")
    report = {
        "format": "cryopit-transfer-conflict-v1",
        "bundle_id": bundle_id,
        "bundle_sha256": verified["bundle_sha256"],
        "source_installation_id": verified["manifest"]["source_installation_id"],
        "source_owner": verified["manifest"].get("source_owner"),
        "site_id": site_id,
        "pit_id": item.get("pit_id"),
        "incoming_revision_id": item.get("revision_id"),
        "result": item.get("result"),
        "message": item.get("message"),
        "record_path": "record.json",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "note": "The original verified transfer ZIP remains the authoritative source of attachment bytes.",
    }
    _write_json_durable(qdir / "conflict.json", report)
    return (qdir / "conflict.json").relative_to(root).as_posix()


def _clear_quarantine(root: Path, bundle_id: str, site_id: str):
    qdir = root / ".transfer-conflicts" / bundle_id / site_id
    if qdir.exists():
        durable_rmtree(qdir)


def _apply_verified_import(bundle, verified, plan, destination_owner,
                           db_path, root: Path, report_path=None):
    bundle_id = verified["manifest"]["bundle_id"]
    bundle_sha = verified["bundle_sha256"]
    import_id = str(uuid.uuid4())

    with scratch(root.parent) as tmp:
        extracted = Path(tmp)
        with zipfile.ZipFile(bundle) as zf:
            for info in _zip_members(zf):
                if info.is_dir() or info.filename == MANIFEST:
                    continue
                target = extracted / info.filename
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=1024 * 1024)
        if sha256_file(Path(bundle)) != bundle_sha:
            raise TransferError(
                "Transfer bundle changed while it was being imported; no data was applied."
            )

        conn = get_conn(db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing_import = conn.execute(
                "SELECT import_id FROM transfer_imports WHERE bundle_id=? AND destination_owner=?",
                (bundle_id, destination_owner),
            ).fetchone()
            if existing_import:
                import_id = existing_import[0]
                conn.execute("DELETE FROM transfer_import_items WHERE import_id=?", (import_id,))
                conn.execute(
                    """UPDATE transfer_imports SET status='running',summary_json=NULL,
                       started_at=datetime('now'),completed_at=NULL,bundle_sha256=?
                       WHERE import_id=?""", (bundle_sha, import_id)
                )
            else:
                conn.execute(
                    """INSERT INTO transfer_imports
                       (import_id,bundle_id,source_installation_id,destination_owner,
                        bundle_sha256,status)
                       VALUES (?,?,?,?,?,'running')""",
                    (import_id, bundle_id,
                     verified["manifest"]["source_installation_id"],
                     destination_owner, bundle_sha),
                )
            conn.execute("COMMIT")
        finally:
            conn.close()

        results = []
        with storage_lock(root):
            for item in plan["items"]:
                site_id = item["site_id"]
                record = verified["records"][site_id]
                action = item["result"]
                message = item["message"]
                if action == "conflict":
                    result_item = {**item}
                    result_item["quarantine"] = _quarantine_item(
                        root, verified, extracted, result_item)
                    results.append(result_item)
                    continue
                if action == "already":
                    _clear_quarantine(root, bundle_id, site_id)
                    results.append({**item})
                    continue

                stage = root / IMPORT_STAGING / bundle_id / site_id
                if stage.exists():
                    durable_rmtree(stage)
                stage.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(extracted / record["folder_prefix"], stage)
                sync_tree(stage)

                conn = get_conn(db_path)
                try:
                    row = conn.execute(
                        "SELECT export_folder,pending_export_folder FROM sites WHERE site_id=?",
                        (site_id,),
                    ).fetchone()
                    old_folder = row[0] if row else None
                    # With only photographs to add, the pit keeps its record and
                    # its name: it may have been changed here since.
                    desired = (old_folder if action == "attachments"
                               else derive_export_folder(record["revisions"][-1]["payload"]))
                    attachment_plan = _prepare_attachment_plan(
                        conn, record, root, old_folder, desired)
                    conn.execute("BEGIN IMMEDIATE")
                    if action == "attachments":
                        conn.execute("UPDATE sites SET pending_export_folder=? WHERE site_id=?",
                                     (desired, site_id))
                        _upsert_attachments(conn, record, attachment_plan)
                    else:
                        _upsert_import_db(conn, record, destination_owner, desired,
                                          bundle_id, attachment_plan)
                    conn.execute("COMMIT")
                    _publish_import(record, root, stage, old_folder, desired,
                                    attachment_plan, action)
                    conn.execute("BEGIN IMMEDIATE")
                    check_files(conn, site_id, root / desired)
                    conn.execute(
                        """UPDATE sites SET export_folder=?,pending_export_folder=NULL,
                           updated_at=datetime('now') WHERE site_id=?""",
                        (desired, site_id),
                    )
                    conn.execute("COMMIT")
                    durable_rmtree(stage)
                    _clear_quarantine(root, bundle_id, site_id)
                    results.append({**item, "result": "imported", "message": message})
                except Exception as exc:
                    try:
                        conn.execute("ROLLBACK")
                    except Exception:
                        pass
                    reason = None if isinstance(exc, TransferError) else stop_reason(exc, root)
                    result_item = {**item, "result": "error", "message": reason or str(exc)}
                    result_item["quarantine"] = _quarantine_item(
                        root, verified, extracted, result_item)
                    results.append(result_item)
                finally:
                    conn.close()
            clear_import_staging(root, db_path)

        final_report = {**plan, "items": results}
        final_report["summary"] = dict(Counter(i["result"] for i in results))
        status = ("complete" if not any(
            i["result"] in {"conflict", "error"} for i in results
        ) else "partial")
        conn = get_conn(db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            for item in results:
                conn.execute(
                    """INSERT OR REPLACE INTO transfer_import_items
                       (import_id,site_id,incoming_revision_id,result,message)
                       VALUES (?,?,?,?,?)""",
                    (import_id, item["site_id"], item.get("revision_id"),
                     item["result"], item.get("message")),
                )
            conn.execute(
                """UPDATE transfer_imports SET status=?,summary_json=?,
                   completed_at=datetime('now') WHERE import_id=?""",
                (status, json.dumps(final_report["summary"], sort_keys=True),
                 import_id),
            )
            conn.execute("COMMIT")
        finally:
            conn.close()
        if report_path:
            _write_json_durable(Path(report_path), final_report)
        return final_report


def import_transfer(bundle, *, destination_owner, db_path=DB_PATH,
                    export_dir=EXPORT_DIR, dry_run=False, report_path=None):
    try:
        destination_owner = normalize_identity(destination_owner)
    except ValueError as exc:
        raise TransferError(
            "A valid trusted destination owner is required for import."
        ) from exc

    # Verify the untrusted ZIP before touching the destination database or
    # export tree. This keeps even a failed real import side-effect free.
    verified = verify_transfer(bundle)
    if dry_run:
        plan = inspect_transfer(
            bundle, destination_owner=destination_owner,
            db_path=db_path, export_dir=export_dir, _verified=verified)
        if report_path:
            Path(report_path).write_text(
                json.dumps(plan, indent=2, sort_keys=True) + "\n", "utf-8"
            )
        return plan

    root = Path(export_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    with maintenance(root):
        # Compared only now that nothing here can change any more.
        init_db(db_path)
        plan = inspect_transfer(
            bundle, destination_owner=destination_owner,
            db_path=db_path, export_dir=root, _verified=verified)
        return _apply_verified_import(
            bundle, verified, plan, destination_owner,
            db_path, root, report_path=report_path)


def _laptop_folder(path: Path):
    """The pits in one laptop's folder in "CryoPit backup" (backup_files.py)."""
    from .backup_files import Reader            # it needs this module
    holds = Reader().read(path)
    if holds is None:
        laptops = [d.name for d in sorted(path.iterdir()) if d.is_dir() and Reader().read(d)]
        raise TransferError(
            f"Name one laptop's folder in {path}: {', '.join(laptops)}." if laptops
            else f"There are no pits from CryoPit in {path}.")
    return holds["pits"].values()


def _take_all(folder: Path, take, data):
    """One report on every pit in a laptop's folder. What stops one pit does not
    stop the others. As with Add on Home, what the laptop deleted stays out."""
    from .backup_files import fetch
    items, deleted = [], 0
    for line in _laptop_folder(folder):
        if line["deleted"]:
            deleted += 1
            continue
        try:
            with tempfile.TemporaryDirectory(prefix="cryopit-") as tmp:
                file = folder / line["file"]
                if file.name == MANIFEST:           # someone unpacked the pit's ZIP
                    fetch(file, Path(tmp) / "pit.zip")
                    file = Path(tmp) / "pit.zip"
                items += take(file)["items"]
        except Exception as exc:
            reason = _why_not(exc, data)
            if reason is None:
                raise
            items.append({"site_id": line["site_id"], "pit_id": line["pit_id"],
                          "result": "error", "message": reason})
    return {"format": FORMAT, "folder": str(folder), "items": items, "deleted_there": deleted,
            "summary": dict(Counter(item["result"] for item in items))}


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
    parser = argparse.ArgumentParser(description="CryoPit field transfer bundles")
    parser.add_argument("--data-dir", default=DATA_DIR,
                        help="CryoPit data folder (default: CRYOPIT_DATA_DIR, else ~/CryoPit-data)")
    sub = parser.add_subparsers(dest="command", required=True)

    exp = sub.add_parser("export", help="Create a one-way field transfer bundle")
    exp.add_argument("--output", required=True)
    exp.add_argument("--owner", default=DEV_USER)
    exp.add_argument("--site-id", action="append", default=[])

    inspect = sub.add_parser("inspect", help="Verify and optionally classify a transfer bundle")
    inspect.add_argument("bundle", help="transfer file, or a laptop's folder in CryoPit backup")
    inspect.add_argument("--owner", help="Destination institutional owner for classification")
    inspect.add_argument("--json", dest="json_path")

    imp = sub.add_parser("import", help="Import safe new or fast-forward revisions")
    imp.add_argument("bundle", help="transfer file, or a laptop's folder in CryoPit backup")
    imp.add_argument("--owner", required=True, help="Trusted destination institutional owner")
    imp.add_argument("--dry-run", action="store_true")
    imp.add_argument("--report")

    args = parser.parse_args(argv)
    data = Path(args.data_dir).expanduser().resolve()
    args.db = str(data / Path(DB_PATH).name)
    args.exports = str(data / Path(EXPORT_DIR).name)
    try:
        if args.command == "export":
            manifest = create_transfer(args.output, db_path=args.db, export_dir=args.exports,
                                       owner=args.owner, site_ids=args.site_id)
            print(f"Created {args.output} with {len(manifest['pits'])} pit(s).")
            waiting = [pit["pit_id"] for pit in manifest["pits"] if pit["pending_uploads"]]
            if waiting:
                print(f"Not every photograph of {', '.join(waiting)} is in CryoPit yet. Open the pit "
                      "to see which, then make the file again.")
            return 0
        folder = Path(args.bundle) if Path(args.bundle).is_dir() else None
        if args.command == "inspect":
            def look(bundle):
                return inspect_transfer(bundle, destination_owner=args.owner,
                                        db_path=args.db, export_dir=args.exports)
            report = _take_all(folder, look, data) if folder else look(args.bundle)
            if args.json_path:
                Path(args.json_path).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", "utf-8")
            _print_report(report)
            return 1 if report["summary"].get("conflict") else 0

        def take(bundle, report_path=None):
            return import_transfer(bundle, destination_owner=args.owner,
                                   db_path=args.db, export_dir=args.exports,
                                   dry_run=args.dry_run, report_path=report_path)
        if folder:
            report = _take_all(folder, take, data)
            if args.report:
                Path(args.report).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", "utf-8")
        else:
            report = take(args.bundle, args.report)
        _print_report(report)
        return 1 if any(k in report["summary"] for k in ("conflict", "error")) else 0
    except Exception as exc:
        reason = _why_not(exc, data)
        if reason is None:
            raise
        print(f"NOT DONE: {reason}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
