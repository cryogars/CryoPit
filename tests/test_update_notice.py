"""A running CryoPit keeps the code it started with, while the files its page is
built from can change on disk. A page edit still shows at the next load; once
CryoPit's own code changes, the page stays the one built with the code that is
running and says to restart, and the log says so once.

    python3 tests/test_update_notice.py
"""
import logging
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CRYOPIT_DATA_DIR", tempfile.mkdtemp(prefix="cryopit-update-"))

from cryopit import make_app, web  # noqa: E402

NOTICE = "CryoPit was updated. Restart it to use the new version."


def fresh():
    web._page_cache.update(stamp=None, html=None)
    web._restart_logged = False


class Patched:
    """Replace attributes of the web module for one block."""

    def __init__(self, **values):
        self.values, self.saved = values, {}

    def __enter__(self):
        for name, value in self.values.items():
            self.saved[name] = getattr(web, name)
            setattr(web, name, value)

    def __exit__(self, *exc):
        for name, value in self.saved.items():
            setattr(web, name, value)


def test_code_stamp_sees_an_edit_an_addition_and_a_removal():
    with tempfile.TemporaryDirectory() as folder:
        code = Path(folder, "a.py")
        code.write_text("x = 1\n")
        Path(folder, "notes.txt").write_text("not code")
        start = web._code_stamp(folder)
        assert start == web._code_stamp(folder)
        Path(folder, "notes.txt").write_text("still not code, but longer")
        assert web._code_stamp(folder) == start, "only .py files are code"
        Path(folder, "._a.py").write_text("macOS's metadata for a.py")
        assert web._code_stamp(folder) == start, "a file Python cannot import is not code"
        code.write_text("x = 2  # edited\n")
        edited = web._code_stamp(folder)
        assert edited != start
        Path(folder, "b.py").write_text("")
        added = web._code_stamp(folder)
        assert added != edited
        Path(folder, "b.py").unlink()
        assert web._code_stamp(folder) != added
    assert web._code_stamp() == web._CODE_AT_START, "CryoPit's own code is unchanged"


def test_a_page_edit_shows_at_the_next_load_while_the_code_is_unchanged():
    fresh()
    page = web._render_form("tester")
    assert NOTICE not in page and "__UPDATE_NOTICE__" not in page
    assembled = web._assemble_page
    with Patched(_assemble_page=lambda: assembled().replace("<body>", "<body><!--edited-->", 1),
                 _sources_stamp=lambda: ("a page file edited",)):
        edited = web._render_form("tester")
    assert "<!--edited-->" in edited and NOTICE not in edited


def test_after_a_code_change_the_page_stays_and_says_to_restart():
    fresh()
    started = web._page()                       # as make_app() builds it at startup
    records = []
    handler = logging.Handler()
    handler.emit = records.append
    logging.getLogger("cryopit").addHandler(handler)
    try:
        # An update on disk: page files that need code this process lacks
        # (a placeholder it cannot fill), and new code.
        with Patched(_assemble_page=lambda: "<html>__NEEDS_NEW_CODE__</html>",
                     _sources_stamp=lambda: ("page files updated",),
                     _code_stamp=lambda folder=None: ("code updated",)):
            assert web._code_changed()
            assert web._page(code_changed=True) is started
            first = web._render_form("tester")
            second = web._render_form("tester")
    finally:
        logging.getLogger("cryopit").removeHandler(handler)
    for page in (first, second):
        assert "__NEEDS_NEW_CODE__" not in page
        assert page.count(NOTICE) == 1
        assert not re.findall(r"__[A-Z][A-Z_]+__", page), "every placeholder is filled"
        assert 'id="tb-home"' in page
    restart = [r for r in records if "Restart CryoPit" in r.getMessage()]
    assert len(restart) == 1 and restart[0].levelno == logging.WARNING, records


def test_the_page_is_built_when_cryopit_starts():
    fresh()
    make_app()
    assert web._page_cache["html"] is not None
    assert "__UPDATE_NOTICE__" in web._page_cache["html"], "filled per request, not cached"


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
        raise SystemExit(f"{failures} update notice tests failed")
    print(f"{len(TESTS)} update notice tests passed")
