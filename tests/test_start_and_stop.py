"""Starting and stopping the real server.

Starting clears away what was left half done the last time: a photograph that was
just arriving, a file that was being made to send. A second CryoPit on the same
folder took the first one's work for that, so it is refused before it touches
anything. Stopping finishes what is under way first.

Run:  python3 tests/test_start_and_stop.py
"""
from __future__ import annotations

import contextlib
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="cryopit-one-"))
# A shell makes what it starts with & ignore Control-C, and that would go on to CryoPit.
signal.signal(signal.SIGINT, signal.default_int_handler)
# Start CryoPit as its launcher does, with a stand-in for the browser.
LAUNCHER = ("import webbrowser; webbrowser.open = lambda url: print('OPENED', url, flush=True); "
            "from cryopit.__main__ import main; main(['--open'])")

# CryoPit with one request that takes a moment, as saving a pit with its figure does.
SLOW = """
import time, cryopit.__main__ as start
from pathlib import Path
make = start.make_app
def with_slow():
    app = make()
    @app.get("/slow")
    def slow():
        Path(start.DATA_DIR, "begun").touch()
        time.sleep(1.5)
        Path(start.DATA_DIR, "finished").touch()
        return "ok"
    return app
start.make_app = with_slow
start.main([])
"""


def _port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start(data, port, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("CRYOPIT_")}
    env.update(PYTHONPATH=str(ROOT), CRYOPIT_DATA_DIR=str(data), CRYOPIT_PORT=str(port))
    return subprocess.Popen([sys.executable, *(args or ("-m", "cryopit"))], cwd=ROOT, env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def _answers(server, port):
    for _ in range(300):
        assert server.poll() is None, server.communicate()[0]
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1):
                return server
        except OSError:
            time.sleep(0.1)
    raise AssertionError("CryoPit did not answer")


def _half_done(data):
    files = [data / "exports" / ".upload-staging" / "upload-1.upload.part",
             data / "exports" / ".download-staging" / "download-1.zip.part"]
    for path in files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("half")
    return files


def test_a_second_one_is_refused_and_leaves_the_firsts_work_alone():
    data, port = TMP / "team", _port()
    first = _answers(_start(data, port), port)
    try:
        files = _half_done(data)
        for other, args in ((port, ()), (_port(), ()),        # as people start it, and another server's way
                            (port, ("-c", "import cryopit; cryopit.make_app()"))):
            second = _start(data, other, *args)
            said = second.communicate(timeout=60)[0]
            assert second.returncode == 1, said
            assert f"CryoPit is already running with the pits in {data}" in said.replace("\r", ""), said
            assert all(path.exists() for path in files), "the first was still working on these"
        assert first.poll() is None
        # Another data folder on the same port is about the port.
        other = _start(TMP / "elsewhere", port)
        said = other.communicate(timeout=60)[0]
        assert other.returncode == 1 and "already in use" in said, said
        assert not (TMP / "elsewhere" / "cryopit.db").exists(), "refused before it began"
    finally:
        first.kill()
        first.communicate()


def test_one_that_was_killed_stops_nobody():
    data, port = TMP / "power-cut", _port()
    first = _answers(_start(data, port), port)
    first.kill()                        # the battery ran out: no goodbye
    said = first.communicate()[0]
    assert f"localhost:{port}" in said, "what it says is in the log at once, for a service too"
    files = _half_done(data)
    port = _port()
    second = _answers(_start(data, port), port)
    try:
        assert not any(path.exists() for path in files), "now they are left over"
    finally:
        second.kill()
        second.communicate()


def test_told_to_stop_it_finishes_what_is_under_way():
    if os.name == "nt":
        return      # Windows ends a program without telling it
    for how in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):  # Control-C, docker stop, the window closed
        data, port = TMP / how.name, _port()
        server = _answers(_start(data, port, "-c", SLOW), port)
        try:
            def ask():
                with contextlib.suppress(OSError):
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/slow", timeout=10)
            threading.Thread(target=ask, daemon=True).start()
            for _ in range(100):
                if (data / "begun").exists():
                    break
                time.sleep(0.05)
            server.send_signal(how)
            said = server.communicate(timeout=20)[0]
            assert server.returncode == 0 and "CryoPit stopped." in said, (how.name, server.returncode, said)
            assert (data / "finished").exists(), f"{how.name} cut a request off"
        finally:
            server.kill()


def test_data_that_cannot_be_used_is_said_in_a_sentence():
    """It was a page of Python, in the window that Start opens."""
    damaged = TMP / "damaged"
    damaged.mkdir()
    (damaged / "cryopit.db").write_bytes(b"not a database at all" * 200)
    a_file = TMP / "a-file"
    a_file.write_text("x")
    cases = {damaged: "The database cannot be read (file is not a database).", a_file: str(a_file)}
    if os.name != "nt" and os.geteuid():        # root may write everywhere
        whole = TMP / "whole"
        server = _answers(_start(whole, port := _port()), port)
        server.terminate()
        server.communicate(timeout=30)
        (whole / "cryopit.db").chmod(0o400)
        cases[whole] = "could not write to the pits' folder"
    for data, reason in cases.items():
        server = _start(data, _port())
        said = server.communicate(timeout=30)[0]
        assert server.returncode == 1 and "Traceback" not in said, said
        assert f"CryoPit cannot use its data in {data}." in said and reason in said, said


def test_start_pressed_twice_opens_the_one_there_is():
    data, port = TMP / "twice", _port()
    pressed = [_start(data, port, "-c", LAUNCHER) for _ in range(2)]
    try:
        for _ in range(600):
            done = [p for p in pressed if p.poll() is not None]
            if done:
                break
            time.sleep(0.1)
        [second] = done
        said = second.communicate()[0]
        assert second.returncode == 0 and f"OPENED http://localhost:{port}" in said, said
        [first] = [p for p in pressed if p is not second]
        _answers(first, port)
    finally:
        for p in pressed:
            p.kill()
            p.wait()


TESTS = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
if __name__ == "__main__":
    import traceback
    failed = 0
    try:
        for test in TESTS:
            try:
                test()
                print("PASS", test.__name__)
            except Exception:
                failed += 1
                print("FAIL", test.__name__)
                traceback.print_exc()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print(f"{len(TESTS) - failed} passed, {failed} failed")
    raise SystemExit(1 if failed else 0)
