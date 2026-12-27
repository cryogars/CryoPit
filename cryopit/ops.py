"""Backup, verification, and restore tools for CryoPit's logical dataset.

The SQLite database and export tree are one dataset. The backup command takes the
files while CryoPit goes on. Then it keeps changes out (storage_lifecycle.maintenance)
while it copies the database and what changed since, checks that nothing changed
meanwhile, and writes a checksummed ZIP while CryoPit goes on again.

Usage:
    python -m cryopit.ops backup        # into backups/ in the data folder
    python -m cryopit.ops backup --output /mnt/backups --keep 14    # every night
    python -m cryopit.ops backup --output /mnt/backups/before-update.zip
    python -m cryopit.ops verify /backups/cryopit-20260805.zip
    python -m cryopit.ops restore /backups/cryopit-20260805.zip --force

`backup` always verifies the ZIP it wrote. Into a folder it keeps a new ZIP only
when something changed since the newest one there, and --keep then deletes the
oldest. Each command works on the data folder set by CRYOPIT_DATA_DIR (default
~/CryoPit-data), or on --data-dir.
"""
from __future__ import annotations

import argparse
import contextlib
import errno
import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from . import __version__
from .config import BACKUP_DIR, DATA_DIR, DB_PATH, EXPORT_DIR
from .db import open_readonly
from .fileutil import (add_to_zip, is_desktop_file, sha256_file, stop_reason,
                       zip_member_digest)
from .download_staging import DOWNLOAD_STAGING_DIRNAME
from .upload_staging import UPLOAD_STAGING_DIRNAME
from .storage_lifecycle import (MaintenanceBusy, cryopit_is_open, durable_replace,
                                durable_unlink, fsync_directory, fsync_file,
                                give_to_its_account, maintenance, SCRATCH, scratch,
                                scratch_file, storage_lock, sync_tree)

KEPT = ".pre-restore-"          # in the name of what a restore replaced
MANIFEST_NAME = "cryopit-backup-manifest.json"
DB_ARCHIVE_NAME = "database/cryopit.db"
EXPORT_PREFIX = "exports/"


class BackupError(RuntimeError):
    pass


def _safe_members(zf: zipfile.ZipFile):
    seen = set()
    for info in zf.infolist():
        name = PurePosixPath(info.filename)
        if name.is_absolute() or ".." in name.parts or "\x00" in info.filename:
            raise BackupError(f"Unsafe path in backup: {info.filename!r}")
        if info.filename in seen:
            raise BackupError(f"Duplicate path in backup: {info.filename!r}")
        seen.add(info.filename)
        # Unix symlinks are encoded in the high mode bits of external_attr.
        if ((info.external_attr >> 16) & 0o170000) == 0o120000:
            raise BackupError(f"Symlinks are not permitted in backups: {info.filename!r}")
        if info.flag_bits & 0x1:
            raise BackupError("Encrypted ZIP members are not supported")
        yield info


def _only_passing(name: str) -> bool:
    """What lies in exports and is no part of the pits: a photograph on its way in,
    a file on its way out, a copy in progress, what a restore replaced, and the
    folder every Linux disk has."""
    return (name in {DOWNLOAD_STAGING_DIRNAME, UPLOAD_STAGING_DIRNAME, "lost+found"}
            or name.startswith((SCRATCH, KEPT)))


def _workplace(export_dir: Path) -> Path:
    """The folder for a copy in progress: the one exports is in, so that the two can
    change places by renaming. But exports can be a disk or a Docker mount of its
    own. That cannot be renamed, and nothing outside can be renamed or linked into
    it, so then the place is exports itself."""
    if not export_dir.is_dir():
        return export_dir.parent
    trial = scratch_file(export_dir.parent, "")
    moved = export_dir / trial.name
    try:
        trial.touch()
        os.rename(trial, moved)
        return export_dir.parent
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
        return export_dir
    finally:
        trial.unlink(missing_ok=True)
        moved.unlink(missing_ok=True)


def _source_fingerprint(db_path: Path, export_dir: Path, *, moving=False) -> dict[str, tuple[int, int]]:
    """Every file with its size and time. With ``moving``, CryoPit is at work
    meanwhile, and what goes just then is left out."""
    result: dict[str, tuple[int, int]] = {}
    # The database and its log. Not the -shm beside them: it holds no data, and
    # whoever only reads leaves a mark in it. On a Mac's folder in Docker that
    # moves its time, and every backup of an idle CryoPit would fail.
    for path, key in ((db_path, "database"),
                      (Path(str(db_path) + "-wal"), "database-wal")):
        if path.exists():
            stat = path.stat()
            result[key] = (stat.st_size, stat.st_mtime_ns)
    folders = [""] if export_dir.exists() else []
    while folders:
        folder = folders.pop()
        try:
            with os.scandir(export_dir / folder) as entries:
                for entry in entries:
                    if not folder and _only_passing(entry.name):    # may come and go during a backup
                        continue
                    if entry.is_symlink():
                        raise BackupError(f"Symlinks are not supported in the export tree: {entry.path}")
                    if entry.is_dir():
                        folders.append(f"{folder}{entry.name}/")
                    elif entry.is_file():
                        stat = entry.stat()
                        result[f"{EXPORT_PREFIX}{folder}{entry.name}"] = (stat.st_size, stat.st_mtime_ns)
        except FileNotFoundError:
            if not moving:
                raise
    return result


def _unique_sibling(path: Path) -> Path:
    """Return ``path`` or a numbered sibling without overwriting prior recovery data."""
    if not path.exists():
        return path
    for index in range(1, 10000):
        candidate = path.with_name(f"{path.name}-{index}")
        if not candidate.exists():
            return candidate
    raise BackupError(f"Could not reserve a rollback path beside {path}")


def _validate_db(path: Path):
    conn = sqlite3.connect(path)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise BackupError(f"SQLite integrity_check failed: {integrity}")
        foreign = conn.execute("PRAGMA foreign_key_check").fetchall()
        if foreign:
            raise BackupError(f"SQLite foreign_key_check found {len(foreign)} violation(s)")
    finally:
        conn.close()


def _files_in(stage: Path) -> list[dict]:
    files = []
    db_copy = stage / "database" / "cryopit.db"
    files.append({"path": DB_ARCHIVE_NAME, "size": db_copy.stat().st_size,
                  "sha256": sha256_file(db_copy)})
    export_copy = stage / "exports"
    if export_copy.exists():
        for path in sorted(export_copy.rglob("*")):
            if path.is_symlink():
                raise BackupError(f"Symlinks are not permitted in backups: {path}")
            if path.is_file():
                rel = EXPORT_PREFIX + path.relative_to(export_copy).as_posix()
                files.append({"path": rel, "size": path.stat().st_size,
                              "sha256": sha256_file(path)})
    return files


def _write_zip(stage: Path, files: list[dict], output: Path, metadata: dict):
    manifest = {
        "format": "cryopit-backup-v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "cryopit_version": __version__,
        "database": DB_ARCHIVE_NAME,
        "exports_prefix": EXPORT_PREFIX,
        "files": files,
        **metadata,
    }
    temp_output = scratch_file(output.parent, ".zip")
    try:
        with zipfile.ZipFile(temp_output, "w", compression=zipfile.ZIP_DEFLATED,
                             compresslevel=6, allowZip64=True) as zf:
            zf.write(stage / DB_ARCHIVE_NAME, DB_ARCHIVE_NAME)
            for item in files[1:]:
                add_to_zip(zf, stage / item["path"], item["path"])
            zf.writestr(MANIFEST_NAME,
                        json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        fsync_file(temp_output)
        verify_backup(temp_output)      # what has a backup's name is one
        durable_replace(temp_output, output)
    finally:
        durable_unlink(temp_output, missing_ok=True)
    return manifest


def create_backup(output, *, db_path=DB_PATH, export_dir=EXPORT_DIR,
                  quiesce_seconds=2.0, unless=None):
    """Write a backup, check it, and return its manifest. Or None, with nothing
    written, when the earlier backup ``unless`` holds the very same files and is
    still intact."""
    db_path = Path(db_path).resolve()
    export_dir = Path(export_dir).resolve()
    output = Path(output).resolve()
    if not db_path.is_file():
        raise BackupError(f"CryoPit database does not exist: {db_path}")
    export_dir.mkdir(parents=True, exist_ok=True)
    try:
        output.relative_to(export_dir)
    except ValueError:
        pass
    else:
        raise BackupError(f"Write backups outside {export_dir} to avoid recursive backups.")
    if output == db_path:
        raise BackupError("Backup output cannot overwrite the active SQLite database.")
    with scratch(_workplace(export_dir)) as temp:
        stage = Path(temp)
        # Every file once while CryoPit goes on, and then, while changes wait, only
        # what changed since. 3,000 pits are 30,000 files: changes waited 15 seconds,
        # which is when they are refused.
        have = _bring_over(export_dir, stage, {}, _source_fingerprint(db_path, export_dir, moving=True),
                           moving=True)
        # maintenance() turns new changes away; the storage lock waits for an
        # archive or a photo that is being saved already. Where there is no such
        # lock (Windows), comparing before and after finds the change.
        with maintenance(export_dir), storage_lock(export_dir):
            time.sleep(max(0.0, quiesce_seconds))
            _copy_dataset(db_path, export_dir, stage, have)
        _validate_db(stage / DB_ARCHIVE_NAME)
        files = _files_in(stage)
        if unless is not None and _holds(unless, files):
            return None
        return _write_zip(stage, files, output, {
            "source_database_name": db_path.name,
            "source_export_name": export_dir.name,
            "quiesce_seconds": quiesce_seconds,
        })


def _holds(bundle, files: list[dict]) -> bool:
    """True when this backup holds exactly these files and is still intact. A
    damaged or unreadable one never counts: then a fresh backup is made."""
    def contents(listed):
        return {(f["path"], f["size"], f["sha256"]) for f in listed}
    try:
        with zipfile.ZipFile(bundle) as zf:
            same = contents(json.loads(zf.read(MANIFEST_NAME))["files"]) == contents(files)
        return same and bool(verify_backup(bundle))
    except Exception:
        return False


def _bring_over(export_dir: Path, stage: Path, have: dict, want: dict, *, moving=False) -> dict:
    """Give stage, which has the files ``have``, the ones in ``want``, and return
    what it has then. Each is a second name (a hard link) where the disk can do that,
    not a copy, which would need as much room again. CryoPit never writes into a file
    that is in place, it puts another there, so this one stays as it is now. Only
    with ``moving`` may one be missing: else the backup would be without it."""
    has = {}
    for name in have.keys() - want.keys():
        (stage / name).unlink()
        with contextlib.suppress(OSError):      # and its folder, if empty: to a Mac, Site and site are one
            os.removedirs((stage / name).parent)
    for name, state in want.items():
        if not name.startswith(EXPORT_PREFIX):
            continue
        if have.get(name) != state:
            source, target = export_dir / name[len(EXPORT_PREFIX):], stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.unlink(missing_ok=True)
            try:
                try:
                    os.link(source, target)
                except OSError:
                    shutil.copy2(source, target)
            except FileNotFoundError:       # on Windows also a path that is too long
                if not moving:
                    raise
                continue
        has[name] = state
    return has


def _copy_dataset(db_path: Path, export_dir: Path, stage: Path, have: dict):
    """Copy the database to stage, and what changed in the pit folders since it has
    the files `have`. Or raise, when something changes meanwhile."""
    (stage / "database").mkdir()
    db_copy = stage / DB_ARCHIVE_NAME
    # Open the source BEFORE fingerprinting and keep it open through the
    # after-check. On an idle WAL database this connection may create the
    # -wal; measuring only after it opens makes that transient file part of a
    # stable baseline rather than a false "data changed" signal. A genuine
    # concurrent write still shows in it.
    src = open_readonly(db_path)
    try:
        before = _source_fingerprint(db_path, export_dir)
        dst = sqlite3.connect(db_copy)
        try:
            src.backup(dst)
        finally:
            dst.close()
        _bring_over(export_dir, stage, have, before)
        if before != _source_fingerprint(db_path, export_dir):
            raise BackupError("CryoPit data changed while the backup was being copied. "
                              "No backup was made; run it again.")
    finally:
        src.close()


def _extract_member(zf: zipfile.ZipFile, info: zipfile.ZipInfo, target: Path):
    target.parent.mkdir(parents=True, exist_ok=True)
    with zf.open(info, "r") as src, target.open("wb") as dst:
        shutil.copyfileobj(src, dst, length=1024 * 1024)


def verify_backup(bundle) -> dict:
    bundle = Path(bundle)
    if not bundle.is_file():
        raise BackupError(f"Backup does not exist: {bundle}")
    with zipfile.ZipFile(bundle) as zf:
        members = list(_safe_members(zf))
        try:
            manifest = json.loads(zf.read(MANIFEST_NAME))
        except KeyError as exc:
            raise BackupError("This ZIP is not a CryoPit backup.") from exc
        except ValueError as exc:
            raise BackupError("The backup's list of files cannot be read.") from exc
        if not isinstance(manifest, dict) or manifest.get("format") != "cryopit-backup-v1":
            raise BackupError("This ZIP is not a CryoPit backup, or a newer CryoPit made it.")
        files = manifest.get("files")
        if not isinstance(files, list) or not all(isinstance(item, dict) for item in files):
            raise BackupError("Backup manifest files must be a list of objects")
        actual_files = {i.filename for i in members if not i.is_dir()}
        declared_files = {item.get("path") for item in files}
        if actual_files != declared_files | {MANIFEST_NAME}:
            raise BackupError("Backup contains undeclared or missing files")
        seen = set()
        for item in files:
            name = item.get("path")
            if not isinstance(name, str) or name in seen:
                raise BackupError("Backup manifest contains an invalid or duplicate path")
            if name != DB_ARCHIVE_NAME and not name.startswith(EXPORT_PREFIX):
                raise BackupError(f"Backup manifest contains an unsupported path: {name}")
            seen.add(name)
            try:
                info = zf.getinfo(name)
            except KeyError as exc:
                raise BackupError(f"Backup file is missing: {name}") from exc
            size, digest = zip_member_digest(zf, info)
            if size != item.get("size"):
                raise BackupError(f"Backup size mismatch: {name}")
            if digest != item.get("sha256"):
                raise BackupError(f"Backup checksum mismatch: {name}")
        if DB_ARCHIVE_NAME not in seen:
            raise BackupError("Backup manifest does not contain the SQLite database")
        with tempfile.TemporaryDirectory(prefix="cryopit-verify-") as temp:
            db_copy = Path(temp) / "cryopit.db"
            _extract_member(zf, zf.getinfo(DB_ARCHIVE_NAME), db_copy)
            _validate_db(db_copy)
    return manifest


CRYOPIT_OPEN = ("CryoPit is open, so nothing was restored. Close its window "
                "(or stop its service), then run this again.")


def _pits_here(db_path: Path, export_dir: Path) -> bool:
    """Whether a restore would replace anything: a CryoPit that was only
    started has a database and an exports folder too, but no pits."""
    if export_dir.is_dir() and any(
            not p.name.startswith(".") and not is_desktop_file(p.name)
            for p in export_dir.iterdir()):
        return True
    if not db_path.exists():
        return False
    try:
        conn = open_readonly(db_path)
        try:
            return any(conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                       for table in ("sites", "deleted_pits"))
        finally:
            conn.close()
    except sqlite3.Error:
        return True   # somebody's, though not readable: not ours to replace unasked


def _fold_in_log(db_path: Path):
    """After a crash the newest pits can still be in the log beside the database
    (-wal). Put them in, so the copy that is kept has them too."""
    if db_path.exists():
        try:
            conn = sqlite3.connect(db_path)
            try:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                conn.close()
        except sqlite3.Error:
            pass   # a damaged database: its log is kept beside it


def _move_all(moves):
    """Rename every pair, or none. On Windows a folder with a file open in Excel
    cannot be moved: then what was moved already goes back."""
    done = []
    try:
        for source, target in moves:
            if source.exists():
                os.replace(source, target)
                done.append((source, target))
    except BaseException:
        for source, target in reversed(done):
            os.replace(target, source)
        raise


def restore_backup(bundle, *, db_path=DB_PATH, export_dir=EXPORT_DIR, force=False):
    bundle = Path(bundle).resolve()
    db_path = Path(db_path).resolve()
    export_dir = Path(export_dir).resolve()
    if cryopit_is_open(db_path.parent):
        raise BackupError(CRYOPIT_OPEN)
    if not force and _pits_here(db_path, export_dir):
        raise BackupError("There are pits here already. To replace them, add --force: "
                          "they are kept beside the restored ones.")
    manifest = verify_backup(bundle)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    place = _workplace(export_dir)
    kept_db = _unique_sibling(db_path.with_name(f"{db_path.name}{KEPT}{stamp}"))
    kept_exports = _unique_sibling(place / (f"{KEPT}{stamp}" if place == export_dir
                                            else f"{export_dir.name}{KEPT}{stamp}"))

    # Each on the disk where it goes, so moving it there is only a rename.
    with scratch(place) as folder, scratch(db_path.parent) as db_folder:
        staged_exports = Path(folder) / "exports"
        staged_db = Path(db_folder) / "cryopit.db"
        staged_exports.mkdir()
        with zipfile.ZipFile(bundle) as zf:
            for item in manifest["files"]:
                name = item["path"]
                target = (staged_db if name == DB_ARCHIVE_NAME
                          else staged_exports / name[len(EXPORT_PREFIX):])
                if name != DB_ARCHIVE_NAME and not target.resolve().is_relative_to(
                        staged_exports.resolve()):   # "exports/C:/…" on Windows
                    raise BackupError(f"Unsafe path in backup: {name!r}")
                _extract_member(zf, zf.getinfo(name), target)
        _validate_db(staged_db)
        sync_tree(folder)
        sync_tree(db_folder)
        with maintenance(export_dir):
            if cryopit_is_open(db_path.parent):   # opened while the ZIP was read
                raise BackupError(CRYOPIT_OPEN)
            _fold_in_log(db_path)
            old, new = [(export_dir, kept_exports)], [(staged_exports, export_dir)]
            if place == export_dir:     # it stays, and what is in it changes places
                old = [(p, kept_exports / p.name) for p in export_dir.iterdir() if not _only_passing(p.name)]
                new = [(p, export_dir / p.name) for p in staged_exports.iterdir()]
                if old:
                    kept_exports.mkdir()
            try:
                _move_all([(Path(f"{db_path}{end}"), Path(f"{kept_db}{end}"))
                           for end in ("-wal", "-shm", "")]
                          + old + [(staged_db, db_path)] + new)
            except BaseException:
                with contextlib.suppress(OSError):
                    kept_exports.rmdir()        # made above, and empty again
                raise
            for parent in {db_path.parent, place}:
                fsync_directory(parent)
    return {"ok": True, "manifest": manifest,
            "previous_database": str(kept_db) if kept_db.exists() else None,
            "previous_exports": str(kept_exports) if kept_exports.exists() else None}


def _at_least_one(text):
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError("a number of backups, 1 or more")
    return int(text)


def _parser():
    parser = argparse.ArgumentParser(description="CryoPit backup and restore tools")
    parser.add_argument("--data-dir", default=DATA_DIR,
                        help="CryoPit data folder (default: CRYOPIT_DATA_DIR, else ~/CryoPit-data)")
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="create a checksummed dataset backup and verify it")
    backup.add_argument("--output", help="folder for the ZIP, which is then named by date and time, "
                                         "or a .zip file (default: backups/ in the data folder)")
    backup.add_argument("--keep", type=_at_least_one, metavar="N",
                        help="keep the newest N backups in that folder and delete the older ones")
    backup.add_argument("--quiesce-seconds", type=float, default=2.0)
    verify = commands.add_parser("verify", help="verify checksums and SQLite integrity")
    verify.add_argument("bundle")
    restore = commands.add_parser("restore", help="restore a verified backup")
    restore.add_argument("bundle")
    restore.add_argument("--force", action="store_true")
    return parser


_NAMED = re.compile(r"cryopit-(\d{4}-\d\d-\d\d-\d{6})(?:-(\d+))?\.zip")


def _new_name(folder: Path) -> Path:
    """A ZIP in this folder named by the date and time, never one that is there."""
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
    output, n = folder / f"cryopit-{stamp}.zip", 1
    while output.exists():
        n += 1
        output = folder / f"cryopit-{stamp}-{n}.zip"
    return output


def _delete_older(folder: Path, keep: int, checked: Path) -> int:
    """Leave the newest `keep` backups. By number, not by age: over a summer
    nothing changes, no new one is made, and the last one gets old. Only ZIPs
    named here count, and the one just checked stays whatever the clock says."""
    others = sorted((m[1], int(m[2] or 1), path) for path in folder.iterdir()
                    if (m := _NAMED.fullmatch(path.name)) and path != checked)
    older = others[:max(0, len(others) - (keep - 1))]
    for *_, path in older:
        path.unlink()
    return len(older)


def main(argv=None):
    args = _parser().parse_args(argv)
    data = Path(args.data_dir).expanduser().resolve()
    db_path = data / Path(DB_PATH).name
    export_dir = data / Path(EXPORT_DIR).name
    try:
        if args.command == "backup":
            if not db_path.is_file():
                raise SystemExit(f"No CryoPit data yet in {data}; nothing to back up.")
            folder, previous = data / Path(BACKUP_DIR).name, None
            if args.output:
                output = Path(args.output).expanduser().resolve()
                folder = output if output.is_dir() else None
                if folder is None and output.suffix.lower() != ".zip":
                    raise BackupError(f"There is no folder {output}. Is its disk connected? "
                                      "(To name the file yourself, end it in .zip.)")
                if folder is None and args.keep:
                    raise BackupError("--keep looks after a folder. Give --output a folder, "
                                      "not a file.")
            if folder is not None:
                existing = sorted(folder.glob("cryopit-*.zip"), key=lambda p: p.stat().st_mtime)
                previous = existing[-1] if existing else None
                output = _new_name(folder)
            manifest = create_backup(output, db_path=db_path, export_dir=export_dir,
                                     quiesce_seconds=args.quiesce_seconds, unless=previous)
            if manifest is None:
                print(f"Nothing has changed since the last backup:\n  {previous}")
                print("It was checked again and is intact, so no new backup was made.")
                output = previous
            else:
                print(f"Backup created and verified: {output}")
                print(f"Files: {len(manifest['files'])}")
                print("Copy it off this computer too (external drive or institutional storage).")
            if args.keep:
                gone = _delete_older(folder, args.keep, output)
                if gone:
                    print(f"Older backups deleted: {gone}. The newest {args.keep} stay.")
        elif args.command == "verify":
            manifest = verify_backup(args.bundle)
            print(f"Backup valid: {Path(args.bundle).resolve()}")
            print(f"Created: {manifest['created_at']}")
        else:
            result = restore_backup(args.bundle, db_path=db_path, export_dir=export_dir,
                                    force=args.force)
            print(f"Restore complete: {data}")
            kept = [p for p in (result["previous_database"], result["previous_exports"]) if p]
            if kept:
                print("What was there before is kept:", *kept, sep="\n  ")
    except Exception as exc:
        reason = (str(exc) if isinstance(exc, (BackupError, MaintenanceBusy))
                  else stop_reason(exc, data))
        if reason is None:
            raise
        failed = ("BACKUP FAILED: {}\nDo not rely on it; keep these messages."
                  if args.command == "backup" else "NOT DONE: {}")
        raise SystemExit(failed.format(reason)) from exc
    finally:
        give_to_its_account(data)


if __name__ == "__main__":
    main()
