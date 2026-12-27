"""Recoverable publication of pit folders.

SQLite and the filesystem cannot participate in one transaction.  CryoPit
therefore records intent in ``sites.pending_export_folder``, builds generated
output privately, publishes with same-filesystem renames, and only then clears
the pending value.  Every interruption is detectable and retryable.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path

from .attachment_storage import check_files, clear_import_staging, finish_imported_photos
from .auth import unforeseen
from .config import EXPORT_DIR, campaign_for
from .db import get_conn
from .export import _fname, export_from_payload, save_csvs_at_folder
from .fileutil import disk_problem, safe_name
from .repository import (NOT_RECORD, _validate_payload, attachment_upload_summary,
                         changed_since, finalize_export, folder_holder, get_site_state,
                         save_pit, sent_before)
from .storage_lifecycle import (durable_rename, durable_replace, durable_rmtree,
                                fsync_file, storage_lock, sync_tree)
_MARKER = ".cryopit-archive.json"


class ArchiveConflict(RuntimeError):
    pass


class ArchiveIntegrityError(RuntimeError):
    pass


def derive_export_folder(payload):
    m = payload.get("meta") or {}
    dstr = (m.get("date") or "").replace("-", "")
    return safe_name(
        f"{campaign_for(m)}_{m.get('pit_id') or 'pit'}_{dstr}", "pit")


def payload_digest(payload):
    clean = {k: v for k, v in payload.items() if k not in NOT_RECORD}
    blob = json.dumps(clean, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _root():
    root = Path(EXPORT_DIR).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _stage(site_id):
    return _root() / ".staging" / site_id


def _path(folder):
    # Folder values are database-recorded safe single components.
    safe = safe_name(folder, "pit")
    if safe != folder:
        raise ArchiveIntegrityError(f"Unsafe recorded export folder: {folder!r}")
    return _root() / safe


def _marker_data(site_id, folder, payload):
    return {
        "site_id": site_id,
        "export_folder": folder,
        "payload_sha256": payload_digest(payload),
        "format": 1,
    }


def _write_marker(folder, data):
    tmp = folder / (_MARKER + ".tmp")
    tmp.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    fsync_file(tmp)
    durable_replace(tmp, folder / _MARKER)


def _read_marker(folder):
    try:
        return json.loads((folder / _MARKER).read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError):
        return None


def _marker_matches(folder, site_id, desired, payload):
    m = _read_marker(folder)
    return bool(m and m.get("site_id") == site_id and
                m.get("export_folder") == desired and
                m.get("payload_sha256") == payload_digest(payload))


@contextlib.contextmanager
def archive_lock():
    """Serialize pit-folder and attachment storage lifecycle operations."""
    with storage_lock(_root()):
        yield


def _build_stage(site_id, desired, payload, render_figures, first_archive):
    stage = _stage(site_id)
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    csvs = export_from_payload(payload)
    csv_count = save_csvs_at_folder(csvs, str(stage))
    png, pdf = render_figures(payload)
    if not png:
        raise RuntimeError("Required profile PNG could not be generated.")
    figdir = stage / "figures"
    figdir.mkdir()
    stem = _fname(payload.get("meta") or {}, "profile").replace(".csv", "")
    (figdir / f"{stem}.png").write_bytes(png)
    fig_count = 1
    if pdf:
        (figdir / f"{stem}.pdf").write_bytes(pdf)
        fig_count += 1
    if first_archive:
        (stage / "uploads").mkdir()
    _write_marker(stage, _marker_data(site_id, desired, payload))
    # Close-to-open visibility is not enough for a field laptop that can lose
    # power. Flush the complete staged tree before publishing its directory
    # entry. Unsupported directory fsync is logged as a degraded guarantee.
    sync_tree(stage)
    return stage, {"csv_count": csv_count, "figure_count": fig_count,
                   "has_png": True, "has_pdf": bool(pdf)}


def _repair_swap(final, name):
    target = final / name
    backup = final / f".cryopit-prev-{name}"
    if backup.exists() and target.exists():
        durable_rmtree(backup)
    elif backup.exists() and not target.exists():
        durable_rename(backup, target)


def _replace_generated(final, stage, name):
    _repair_swap(final, name)
    target = final / name
    source = stage / name
    backup = final / f".cryopit-prev-{name}"
    if not source.exists():
        raise ArchiveIntegrityError(f"Staging output is missing {name}/")
    if target.exists():
        durable_rename(target, backup)
    try:
        durable_rename(source, target)
    except Exception:
        if backup.exists() and not target.exists():
            durable_rename(backup, target)
        raise
    if backup.exists():
        durable_rmtree(backup)


def _when(created_at):
    """"at 10:42" today, "on 2026-12-19 at 10:42" before: a revision's UTC
    time, as this computer's clock shows it."""
    try:
        t = datetime.fromisoformat(created_at).replace(tzinfo=timezone.utc).astimezone()
    except (TypeError, ValueError):
        return "since"
    day = "" if t.date() == datetime.now().astimezone().date() else f"on {t:%Y-%m-%d} "
    return f"{day}at {t:%H:%M}"


def folder_clash(site_id, pit_id, desired):
    """Why ``desired`` cannot be this pit's folder, else None.

    A folder name keeps only letters, digits, - and _ (safe_name), so "Pit 1"
    and "Pit_1" fold to one name; and macOS and Windows disks ignore capitals,
    so "Ridge" and "RIDGE" do too, and CryoPit ignores them on every system.
    Checked before anything is saved: a pit saved with a folder it cannot have
    would wait to be published for ever.
    """
    holder = folder_holder(desired, site_id)
    # The very same Pit ID is save_pit()'s to answer: a new form is offered
    # that pit to load, a loaded one is told the ID is taken.
    if holder and holder["mine"] and holder["pit_id"] == pit_id:
        return None
    if holder:
        other = f"pit “{holder['pit_id']}”" if holder["mine"] else "a pit of another account"
        return (f"Pit ID “{pit_id}” would share the folder {desired} with {other}: folder "
                "names keep only letters, digits, - and _, and ignore capitals. "
                "Choose another Pit ID.")
    state = get_site_state(site_id) if site_id else None
    own = {state["export_folder"], state["pending_export_folder"]} if state else set()
    for entry in _root().iterdir():
        if entry.name.lower() == desired.lower() and entry.name not in own:
            return (f"A folder named {entry.name} is already in the exports folder, and no "
                    "pit has it. Move it out of exports, or choose another Pit ID.")
    return None


def _resolve_rearchive_folder(site_id, old_name, desired):
    old = _path(old_name)
    new = _path(desired)
    if old_name == desired:
        return old
    old_exists, new_exists = old.is_dir(), new.is_dir()
    if old_exists and not new_exists:
        durable_rename(old, new)
        return new
    if old_exists and new_exists and old.samefile(new):
        # Only capitals changed, on a disk that ignores them: one folder.
        durable_rename(old, new)
        return new
    if not old_exists and new_exists:
        marker = _read_marker(new)
        # It is valid for the marker still to name the old folder here: the
        # directory rename may have completed before generated output/marker.
        if marker and marker.get("site_id") not in (None, site_id):
            raise ArchiveConflict(f"The folder {new.name} in exports belongs to another pit. "
                                  "Move it out of exports, then try again.")
        return new
    raise ArchiveConflict(f"The folders {old.name} and {new.name} are both in exports, and this "
                          "pit can have one. Move the wrong one out of exports, then try again.")


def _finish(site_id, desired, final):
    """The pit's own files are in place: what an interrupted import still owes
    it, and then the database says it is complete."""
    with contextlib.closing(get_conn()) as conn:
        check_files(conn, site_id, final)       # what is here goes where it belongs first
    finish_imported_photos(site_id, final)
    if not finalize_export(site_id, desired):
        raise ArchiveIntegrityError("Filesystem published, but SQLite finalization failed.")
    with contextlib.closing(get_conn()) as conn:
        check_files(conn, site_id, final)
    clear_import_staging(_root())


def publish_pending(site_id, payload, render_figures):
    """Publish one already-pending DB state. Safe to call repeatedly."""
    state = get_site_state(site_id, include_raw=False)
    if not state:
        raise ArchiveIntegrityError("Pending pit no longer exists.")
    desired = state["pending_export_folder"]
    if not desired:
        return {"folder": str(_path(state["export_folder"])), "recovered": False}
    old_name = state["export_folder"]
    final = _path(desired)
    # A folder that was moved or deleted by hand is made again, as at first: what
    # is in it comes from the database, and the photographs that were in it are
    # marked as missing (check_files).
    first = not old_name or not (_path(old_name).is_dir() or final.is_dir())

    # A completed final marker means the filesystem side already finished; only
    # SQLite finalization remains.
    if final.is_dir() and _marker_matches(final, site_id, desired, payload):
        shutil.rmtree(_stage(site_id), ignore_errors=True)      # what is left of it is scrap
        _finish(site_id, desired, final)
        return {"folder": str(final), "recovered": True}

    stage, counts = _build_stage(site_id, desired, payload, render_figures, first)
    if first:
        if final.exists():
            marker = _read_marker(final)
            if not marker or marker.get("site_id") != site_id:
                raise ArchiveConflict(f"A folder named {final.name} is in exports already, and no "
                                      "pit has it. Move it out of exports, then try again.")
            raise ArchiveConflict(f"The folder {final.name} in exports is not complete. "
                                  "Move it out of exports, then try again.")
        final.parent.mkdir(parents=True, exist_ok=True)
        durable_rename(stage, final)
    else:
        final = _resolve_rearchive_folder(site_id, old_name, desired)
        _replace_generated(final, stage, "csv")
        _replace_generated(final, stage, "figures")
        # uploads/ is deliberately untouched.
        _write_marker(final, _marker_data(site_id, desired, payload))
        shutil.rmtree(stage, ignore_errors=True)    # the marker in it, which was copied

    _finish(site_id, desired, final)
    counts.update({"folder": str(final), "recovered": False})
    return counts


def recover_pending(site_id, render_figures):
    """Finish an interrupted first archive or re-archive from stored raw_json."""
    with archive_lock():
        state = get_site_state(site_id, include_raw=True)
        if not state:
            raise ArchiveIntegrityError("Pit not found.")
        if not state["pending_export_folder"]:
            return {"ok": True, "site_id": site_id, "already_complete": True,
                    "folder": str(_path(state["export_folder"]))}
        try:
            payload = json.loads(state["raw_json"] or "{}")
        except (ValueError, json.JSONDecodeError) as exc:
            raise ArchiveIntegrityError(f"Pending pit has invalid raw JSON: {exc}") from exc
        result = publish_pending(site_id, payload, render_figures)
        return {"ok": True, "site_id": site_id, **result,
                "photo_uploads": attachment_upload_summary(site_id)}


def archive_payload(payload, site_id, render_figures):
    """Create/update the DB pending state, publish it, and return API data."""
    with archive_lock():
        interrupted = False   # this pit's last archive, finished here first
        again = not site_id and sent_before(payload)
        if again:
            site_id = again
        if site_id:
            prior = get_site_state(site_id, include_raw=True)
            if not prior:
                from .trash import deleted_message   # trash.py imports this module
                return {"ok": False, "msg": deleted_message(site_id) or "Loaded pit was not found."}
            if prior["pending_export_folder"]:
                # Complete the previous intent before accepting newer edits.
                # A still-unresolved conflict is a normal recoverable response,
                # not an uncaught 500 from the archive endpoint.
                try:
                    recover_payload = json.loads(prior["raw_json"] or "{}")
                    publish_pending(site_id, recover_payload, render_figures)
                    interrupted = True
                except (ArchiveConflict, ArchiveIntegrityError) as exc:
                    return {"ok": False, "pending": True, "site_id": site_id,
                            "pit_id": prior["pit_id"], "msg": str(exc)}
                except Exception as exc:
                    said = unforeseen(logging.getLogger(__name__), "pending archive recovery failed")
                    return {"ok": False, "pending": True, "site_id": site_id,
                            "pit_id": prior["pit_id"],
                            "msg": disk_problem(exc, EXPORT_DIR) or said}

        # Validate before the folder name is derived from meta: a malformed
        # payload (e.g. a numeric date) must be a 400, not a crash here.
        # save_pit() validates again, which also covers transfer imports.
        err = _validate_payload(payload)
        if err:
            return {"ok": False, "msg": err}
        # A pit records the campaign it is filed under. Left to CRYOPIT_CAMPAIGN,
        # its folder would be called something else on another laptop.
        payload["meta"]["campaign"] = campaign_for(payload["meta"])
        # Archived elsewhere since this form opened the pit (another tab, a
        # phone on the same Wi-Fi): say so rather than replace it unseen.
        # Its own first archive, sent again, is no change either.
        if site_id and (again or "base_revision_id" in payload):
            changed = changed_since(site_id, payload.get("base_revision_id"), payload)
            if changed:
                when = _when(changed["created_at"])
                return {"ok": False, "changed": True, "site_id": site_id,
                        "pit_id": prior["pit_id"], "revision_id": changed["revision_id"],
                        "msg": f"{prior['pit_id']} was archived {when}, and this form has changed since."
                        if again else f"{prior['pit_id']} was archived from another window or device "
                                      f"{when}, after this form opened it."}
        desired = derive_export_folder(payload)
        clash = folder_clash(site_id, ((payload.get("meta") or {}).get("pit_id") or "").strip(),
                             desired)
        if clash:
            return {"ok": False, "msg": clash}
        status, info = save_pit(payload, site_id=site_id,
                                pending_export_folder=desired)
        if status == "exists":
            return {"ok": False, "exists": True, **info,
                    "msg": "Load the existing pit before editing it."}
        if status == "error":
            return {"ok": False, "msg": info}
        site_id = info["site_id"]
        try:
            result = publish_pending(site_id, payload, render_figures)
        except (ArchiveConflict, ArchiveIntegrityError) as exc:
            return {"ok": False, "pending": True, "site_id": site_id,
                    "pit_id": info["pit_id"], "revision_id": info["revision_id"],
                    "msg": str(exc)}
        except Exception as exc:
            said = unforeseen(logging.getLogger(__name__), "archive publication failed")
            return {"ok": False, "pending": True, "site_id": site_id,
                    "pit_id": info["pit_id"], "revision_id": info["revision_id"],
                    "msg": disk_problem(exc, EXPORT_DIR) or said}
        # An archive with nothing changed (only photographs added, say) finds its
        # files in place, as a recovery does; only a recovery is called one.
        return {"ok": True, **info, **result, "recovered": interrupted,
                "photo_uploads": attachment_upload_summary(site_id)}
