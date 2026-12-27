"""Recently Deleted: a deleted pit is kept whole for 30 days, then removed.

Deleting takes the pit out of the live tables and the archive at once, so no
list, search or copy meets it: its rows are kept together in one
deleted_pits record, and its folder moves to exports/.deleted/<site_id>.
Restore puts both back as they were, revisions and photos included.

The database decides where a pit is, and the disk follows. Each step commits
the database first and then moves the folder, so a crash between the two
leaves a folder in the wrong place, which settle() moves on the next start.

Deleting is editing: a deployment without CRYOPIT_ENABLE_EDIT refuses it
(web.py), and each owner sees and restores only their own pits.
"""
import contextlib
import json
import logging
import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from .archive_lifecycle import _path, _read_marker, _root, archive_lock
from .attachment_storage import check_files
from .auth import current_user
from .db import get_conn
from .repository import folder_holder
from .storage_lifecycle import durable_rename, fsync_directory

KEEP_DAYS = 30
TRASH = ".deleted"
# Every table holding a pit's rows, parents first: restore inserts in this
# order. Each references sites(site_id) ON DELETE CASCADE, so deleting the
# sites row removes them all.
PIT_TABLES = ("sites", "site_revisions", "site_observers", "site_instruments", "layers",
              "ssa_calibration", "attachments", "attachment_uploads", "swe_samples", "sent_pits")
_ORDER = {"site_revisions": "revision_number", "attachments": "attachment_id"}
_log = logging.getLogger(__name__)


class TrashError(RuntimeError):
    """Why a pit cannot be deleted or restored now, in the user's words."""

    def __init__(self, msg, status=409):
        super().__init__(msg)
        self.status = status


def _site_id(site_id):
    """The canonical UUID, or TrashError: a site ID becomes a folder name."""
    try:
        sid = str(uuid.UUID(str(site_id)))
    except (ValueError, TypeError, AttributeError):
        raise TrashError("No such pit.", 404) from None
    if sid != site_id:
        raise TrashError("No such pit.", 404)
    return sid


def _trash_dir(site_id):
    return _root() / TRASH / _site_id(site_id)


def _rows(conn, site_id):
    out = {}
    for table in PIT_TABLES:
        order = _ORDER.get(table)
        cur = conn.execute(f"SELECT * FROM {table} WHERE site_id=?"
                           + (f" ORDER BY {order}" if order else ""), (site_id,))
        cols = [d[0] for d in cur.description]
        out[table] = [dict(zip(cols, r)) for r in cur.fetchall()]
    return out


def _insert_rows(conn, rows):
    for table in PIT_TABLES:
        # Only the columns the table has now: a column added by an upgrade
        # since the pit was deleted takes its default.
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for row in rows.get(table, []):
            cols = [c for c in row if c in have]
            conn.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES "
                         f"({','.join('?' for _ in cols)})", [row[c] for c in cols])


def _days_left(deleted_at):
    when = datetime.fromisoformat(deleted_at).replace(tzinfo=timezone.utc)
    left = when + timedelta(days=KEEP_DAYS) - datetime.now(timezone.utc)
    if left.total_seconds() <= 0:
        return 0
    return left.days + (1 if left.seconds or left.microseconds else 0)


def settle(site_id):
    """Move this pit's folder to where the database says the pit is."""
    site_id = _site_id(site_id)
    with archive_lock():
        conn = get_conn()
        try:
            trashed = conn.execute("SELECT export_folder FROM deleted_pits WHERE site_id=?",
                                   (site_id,)).fetchone()
            live = conn.execute("SELECT export_folder FROM sites WHERE site_id=?",
                                (site_id,)).fetchone()
        finally:
            conn.close()
        trash = _trash_dir(site_id)
        if trashed:
            folder = _path(trashed[0])
            if not folder.is_dir() or trash.exists():
                return
            marker = _read_marker(folder)
            if marker and marker.get("site_id") == site_id:
                trash.parent.mkdir(exist_ok=True)
                durable_rename(folder, trash)
            else:
                # Not provably this pit's folder: left where it is.
                _log.warning("deleted pit %s: %s is not its folder; left in place", site_id, folder)
        elif live and live[0]:
            folder = _path(live[0])
            if trash.is_dir() and not folder.exists():
                durable_rename(trash, folder)
        elif trash.exists():
            shutil.rmtree(trash)
            fsync_directory(trash.parent)


def settle_all():
    """At startup: every pit's folder where it belongs, and expired pits gone."""
    with archive_lock():
        conn = get_conn()
        try:
            ids = {r[0] for r in conn.execute("SELECT site_id FROM deleted_pits")}
        finally:
            conn.close()
        base = _root() / TRASH
        if base.is_dir():
            for entry in base.iterdir():
                try:
                    ids.add(_site_id(entry.name))
                except TrashError:
                    pass   # not CryoPit's: left alone
        for site_id in sorted(ids):
            try:
                settle(site_id)
            except Exception:
                _log.exception("Recently Deleted: could not settle %s", site_id)
    purge_expired()


def move_to_trash(site_id):
    site_id = _site_id(site_id)
    owner = current_user()
    with archive_lock():
        conn = get_conn()
        try:
            row = conn.execute(
                """SELECT pit_id, site, location, date, export_folder, pending_export_folder
                   FROM sites WHERE site_id=? AND owner=?""", (site_id, owner)).fetchone()
            if not row:
                # The answer to the first try got lost, or another window was first.
                there = conn.execute("SELECT pit_id FROM deleted_pits WHERE site_id=? AND owner=?",
                                     (site_id, owner)).fetchone()
                if there:
                    return {"pit_id": there[0], "keep_days": KEEP_DAYS}
                raise TrashError("That pit is not in the database: it may have been "
                                 "deleted already.", 404)
            pit_id, site, location, date, folder, pending = row
            if pending or not folder:
                raise TrashError(f"{pit_id}'s last archive was interrupted. Recover it on "
                                 "Home, then delete it.")
            conn.execute("BEGIN IMMEDIATE")
            try:
                rows = _rows(conn, site_id)
                conn.execute(
                    """INSERT INTO deleted_pits(site_id, owner, pit_id, site, location, date,
                                                export_folder, rows_json)
                       VALUES (?,?,?,?,?,?,?,?)""",
                    (site_id, owner, pit_id, site, location, date, folder,
                     json.dumps(rows, ensure_ascii=False, separators=(",", ":"))))
                conn.execute("DELETE FROM sites WHERE site_id=?", (site_id,))
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()
        settle(site_id)
    return {"pit_id": pit_id, "keep_days": KEEP_DAYS}


def deleted_pit_id(site_id):
    """The Pit ID, when site_id is one of this owner's pits in Recently Deleted."""
    try:
        site_id = _site_id(site_id)
    except TrashError:
        return None
    conn = get_conn()
    try:
        row = conn.execute("SELECT pit_id FROM deleted_pits WHERE site_id=? AND owner=?",
                           (site_id, current_user())).fetchone()
    finally:
        conn.close()
    return row[0] if row else None


def deleted_message(site_id):
    """What to tell a form or a photo upload that names a deleted pit, or None."""
    pid = deleted_pit_id(site_id)
    return (f"{pid} was deleted. Restore it from Recently Deleted on Home to work on it again."
            if pid else None)


def list_trash():
    purge_expired()
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT site_id, pit_id, site, location, date, deleted_at FROM deleted_pits
               WHERE owner=? ORDER BY deleted_at DESC, pit_id""", (current_user(),)).fetchall()
    finally:
        conn.close()
    return [{"site_id": r[0], "pit_id": r[1], "site": r[2], "location": r[3], "date": r[4],
             "deleted_at": r[5], "days_left": _days_left(r[5])} for r in rows]


def count_trash():
    purge_expired()
    conn = get_conn()
    try:
        return conn.execute("SELECT COUNT(*) FROM deleted_pits WHERE owner=?",
                            (current_user(),)).fetchone()[0]
    finally:
        conn.close()


def restore(site_id):
    site_id = _site_id(site_id)
    owner = current_user()
    with archive_lock():
        conn = get_conn()
        try:
            rec = conn.execute(
                "SELECT pit_id, export_folder, rows_json FROM deleted_pits WHERE site_id=? AND owner=?",
                (site_id, owner)).fetchone()
            if not rec:
                back = conn.execute("SELECT pit_id FROM sites WHERE site_id=? AND owner=?",
                                    (site_id, owner)).fetchone()
                if back:            # already: the answer got lost, or another window was first
                    return {"pit_id": back[0]}
                raise TrashError("That pit is no longer in Recently Deleted.", 404)
            pit_id, folder, rows_json = rec
            if conn.execute("SELECT 1 FROM sites WHERE site_id=?", (site_id,)).fetchone():
                raise TrashError(f"{pit_id} is in the database again already.")
            if conn.execute("SELECT 1 FROM sites WHERE owner=? AND pit_id=?",
                            (owner, pit_id)).fetchone():
                raise TrashError(f"A pit named {pit_id} was archived since. Give that one "
                                 "another Pit ID, then restore this one.")
            holder = folder_holder(folder)
            if holder:
                other = f"pit {holder['pit_id']}" if holder["mine"] else "a pit of another account"
                raise TrashError(f"Its folder, {folder}, is {other}'s now. Give that pit "
                                 "another Pit ID, then restore this one.")
            trash = _trash_dir(site_id)
            for entry in _root().iterdir():
                if entry.name.lower() == folder.lower():
                    marker = _read_marker(entry)
                    if not (marker and marker.get("site_id") == site_id and not trash.exists()):
                        raise TrashError(f"A folder named {entry.name} is in the exports "
                                         "folder now. Move it out of exports, then restore.")
            conn.execute("BEGIN IMMEDIATE")
            try:
                _insert_rows(conn, json.loads(rows_json))
                conn.execute("DELETE FROM deleted_pits WHERE site_id=?", (site_id,))
                conn.execute("COMMIT")
            except sqlite3.IntegrityError as exc:
                conn.execute("ROLLBACK")
                raise TrashError(f"{pit_id} clashes with what was archived or imported "
                                 f"since ({exc}).") from exc
            except Exception:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()
        settle(site_id)
        with contextlib.closing(get_conn()) as conn:    # its folder may have been moved away by hand
            check_files(conn, site_id, _path(folder))
    return {"pit_id": pit_id}


def delete_now(site_id, owner=None):
    site_id = _site_id(site_id)
    owner = owner or current_user()
    with archive_lock():
        conn = get_conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            gone = conn.execute("DELETE FROM deleted_pits WHERE site_id=? AND owner=?",
                                (site_id, owner)).rowcount
            if gone:   # its copy leaves the backup folder too
                conn.execute("INSERT OR REPLACE INTO forgotten_pits(site_id) VALUES (?)", (site_id,))
            conn.execute("COMMIT")
            already = conn.execute(     # the answer got lost, or another window was first
                """SELECT 1 FROM forgotten_pits WHERE site_id=:id
                    AND NOT EXISTS (SELECT 1 FROM sites WHERE site_id=:id)""", {"id": site_id}).fetchone()
        finally:
            conn.close()
        if not (gone or already):
            raise TrashError("That pit is no longer in Recently Deleted.", 404)
        settle(site_id)


def purge_expired():
    """Remove, for good, pits deleted more than KEEP_DAYS days ago."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    conn = get_conn()
    try:
        old = conn.execute("SELECT site_id, owner FROM deleted_pits WHERE deleted_at <= ?",
                           (cutoff,)).fetchall()
    finally:
        conn.close()
    for site_id, owner in old:
        try:
            delete_now(site_id, owner)
        except TrashError:
            pass   # removed meanwhile
        except Exception:
            _log.exception("Recently Deleted: could not remove %s", site_id)
