"""The server writes each log line once."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# A stand-in for Waitress whose serve() does what the real one does first,
# logging.basicConfig(), then logs as a running server would and returns.
SERVER = r'''
import logging, sys, types
fake = types.ModuleType("waitress")
def serve(app, **kw):
    logging.basicConfig()
    logging.getLogger("cryopit.repository").error("pit persistence failed")
    logging.getLogger("cryopit").info("an informational line")
    logging.getLogger("waitress.queue").warning("Task queue depth is 1")
fake.serve = serve
sys.modules["waitress"] = fake
import cryopit.__main__ as entry
entry._preflight_bind = lambda: None
entry.main([])
'''


def _run():
    env = os.environ.copy()
    env.update({"PYTHONPATH": str(ROOT), "CRYOPIT_DATA_DIR": tempfile.mkdtemp(prefix="cryopit-log-"),
                "CRYOPIT_LOG_LEVEL": "INFO"})
    out = subprocess.run([sys.executable, "-c", SERVER], cwd=ROOT, env=env,
                         text=True, capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return out.stderr


def test_an_error_is_logged_once():
    log = _run()
    assert log.count("pit persistence failed") == 1, log
    assert "ERROR in cryopit.repository: pit persistence failed" in log, log


def test_the_app_log_level_still_applies_and_server_warnings_still_show():
    log = _run()
    assert log.count("an informational line") == 1, log
    assert log.count("Task queue depth is 1") == 1, log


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
        raise SystemExit(f"{failures} server logging tests failed")
    print(f"{len(TESTS)} server logging tests passed")
