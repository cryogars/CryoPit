"""CryoPit refuses to serve on a SQLite that can deadlock (3.51.0 and 3.51.1)."""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cryopit.db import sqlite_problem


def test_the_deadlocking_versions_are_refused_outside_windows():
    for version in ("3.51.0", "3.51.1"):
        msg = sqlite_problem(version, "posix")
        assert msg and version in msg, msg
        # it names the way out, not just the problem
        assert "brew upgrade sqlite" in msg and "3.51.2" in msg, msg


def test_other_versions_and_windows_are_served():
    for version in ("3.40.1", "3.46.1", "3.50.4", "3.51.2", "3.54.0", "3.55.0"):
        assert sqlite_problem(version, "posix") is None, version
    # the bug is in SQLite's Unix file layer; Windows never had it
    assert sqlite_problem("3.51.0", "nt") is None


def test_make_app_refuses_before_opening_the_database():
    """A refused start never touches the data: the check runs before init_db."""
    if os.name == "nt":
        return
    import cryopit.db as db
    from cryopit import make_app
    opened = []
    real_version, real_init = sqlite3.sqlite_version, db.init_db
    sqlite3.sqlite_version = "3.51.0"
    db.init_db = lambda *a, **k: opened.append(True)
    try:
        make_app()
    except SystemExit as e:
        assert "SQLite 3.51.0" in str(e.code), e.code
    else:
        raise AssertionError("make_app served on SQLite 3.51.0")
    finally:
        sqlite3.sqlite_version, db.init_db = real_version, real_init
    assert not opened, "init_db ran before the SQLite check"


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in fns:
        try:
            fn()
            print("PASS", fn.__name__)
        except Exception as e:  # noqa: BLE001 - report every failure
            failed += 1
            print("FAIL", fn.__name__, repr(e))
    print(f"{len(fns) - failed} sqlite guard tests passed" if not failed
          else f"{failed} sqlite guard tests failed")
    sys.exit(1 if failed else 0)
