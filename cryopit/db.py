"""SQLite: the schema, the database's creation, and connections.

``schema.sql`` is the database's whole shape. CryoPit has no migrations: a
start creates what is missing and refuses a database it does not recognise.
"""
from __future__ import annotations

import os
import sqlite3

from .config import DB_PATH
from .revisions import ensure_installation_id

_HERE = os.path.dirname(os.path.abspath(__file__))
_SCHEMA_SQL = os.path.join(_HERE, "schema.sql")

# SQLite 3.51.0 added detection of broken POSIX advisory locks, and it can
# deadlock: a thread closing the database and another opening it wait on each
# other for ever, and every request after them hangs. CryoPit opens a
# connection per request from several threads, which is that race; on
# 2026-12-18 a test server froze this way twice. 3.51.2 fixed it. The code is
# in SQLite's Unix file layer, so Windows never had it.
_DEADLOCKING_SQLITE = ("3.51.0", "3.51.1")


def sqlite_problem(version=None, osname=None):
    """Why CryoPit must not serve on this Python's SQLite, or None."""
    version = version or sqlite3.sqlite_version
    osname = osname or os.name
    if osname == "nt" or version not in _DEADLOCKING_SQLITE:
        return None
    return (
        f"\nThis Python uses SQLite {version}, which has a bug that can freeze\n"
        "CryoPit (fixed in SQLite 3.51.2). Update SQLite, then start CryoPit again:\n"
        "  Python from Homebrew:  brew upgrade sqlite\n"
        "  Linux:                 update the system's sqlite package\n"
        "  any other Python:      update it, or use one with SQLite 3.51.2 or newer"
    )


def _load_schema():
    with open(_SCHEMA_SQL, encoding="utf-8") as f:
        return f.read()


def _tables(conn):
    return {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}


def _columns(conn, table):
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]


def _guard_foreign_db(conn, path=None):
    tables = _tables(conn)
    if not tables:
        return
    if "sites" in tables and "site_id" in _columns(conn, "sites"):
        return
    target = path or DB_PATH
    raise SystemExit(
        f"{target!r} is an SQLite database this CryoPit does not recognise (its "
        f"tables: {', '.join(sorted(tables))}). Refusing to modify it; "
        "set CRYOPIT_DATA_DIR to another folder."
    )


def init_db(path=None):
    """Create the database from schema.sql, or check that an existing one is
    CryoPit's. Every statement there is IF NOT EXISTS or inserts only what is
    missing, so a start changes nothing in a database that is already whole."""
    path = os.path.abspath(path or DB_PATH)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        _guard_foreign_db(conn, path)
        conn.executescript(_load_schema())
        ensure_installation_id(conn)
        conn.commit()
    finally:
        conn.close()


def open_readonly(db_path):
    """Open a CryoPit database for reading, with WAL reader state initialised.

    A read-only (mode=ro) connection is tried first. Some SQLite builds
    (Apple's among them) cannot open a WAL-mode database read-only when its
    -wal file is absent, which happens after a restore or after copying the
    database file on its own, and fail with "unable to open database file".
    The fallback is an ordinary connection with query_only on: it may create
    the -wal/-shm sidecars, which are not a data change, but it cannot write.
    """
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        # sqlite3.connect() is lazy; the first real read initialises the
        # WAL/SHM reader state (and may create the sidecars). Callers such as
        # the backup measure a baseline after this returns.
        src.execute("PRAGMA schema_version").fetchone()
        return src
    except sqlite3.OperationalError:
        src.close()
    src = sqlite3.connect(db_path)
    try:
        src.execute("PRAGMA query_only=ON")
        src.execute("PRAGMA schema_version").fetchone()
    except BaseException:
        src.close()
        raise
    return src


def get_conn(path=None):
    conn = sqlite3.connect(path or DB_PATH, timeout=10, isolation_level=None)
    from .config import SQLITE_JOURNAL
    conn.execute(f"PRAGMA journal_mode={SQLITE_JOURNAL}")
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn
