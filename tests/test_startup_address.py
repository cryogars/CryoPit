"""Startup says where CryoPit can be opened, a phone on the network included."""
from __future__ import annotations

import ipaddress
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Start CryoPit with a stand-in for Waitress, on a network that gives this
# computer {address!r} (None: no network), inside a container or not.
SERVER = r'''
import sys, types
sys.modules["waitress"] = types.SimpleNamespace(serve=lambda app, **kw: None)
import cryopit.__main__ as entry
entry._preflight_bind = lambda: None
entry._network_address = lambda: {address!r}
entry._in_container = lambda: {container!r}
entry.main([])
'''


def _startup(host, address="192.168.1.23", container=False):
    """The serving lines of the startup summary with CRYOPIT_HOST=host."""
    env = os.environ.copy()
    env.update({"PYTHONPATH": str(ROOT), "CRYOPIT_HOST": host, "CRYOPIT_PORT": "8502",
                "CRYOPIT_DATA_DIR": tempfile.mkdtemp(prefix="cryopit-startup-")})
    out = subprocess.run(
        [sys.executable, "-c", SERVER.format(address=address, container=container)],
        cwd=ROOT, env=env, text=True, capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("  serving  :"))
    end = next(i for i in range(start + 1, len(lines)) if not lines[i].startswith(" " * 13))
    return [line.split(":", 1)[1].strip() if i == start else line.strip()
            for i, line in enumerate(lines[start:end], start)]


def test_on_this_computer_only_its_own_address_is_shown():
    assert _startup("127.0.0.1") == ["http://localhost:8502"]


def test_on_every_interface_a_phone_gets_an_address_it_can_open():
    # "http://0.0.0.0:8502" opens nowhere: the summary used to show only that.
    assert _startup("0.0.0.0") == [
        "http://localhost:8502 on this computer",
        "http://192.168.1.23:8502 on phones and computers on this network"]


def test_without_a_network_it_says_so():
    lines = _startup("0.0.0.0", address=None)
    assert lines[1] == "no network address found: is this computer on a network?", lines


def test_one_address_is_shown_as_it_is():
    assert _startup("192.168.1.50") == ["http://192.168.1.50:8502"]


def test_in_a_container_the_host_decides_the_address():
    lines = _startup("0.0.0.0", container=True)
    assert lines == ["port 8502 of this container: open the host's address and published port"], lines


def test_the_address_found_is_a_real_ipv4_address_or_none():
    import cryopit.__main__ as entry
    address = entry._network_address()
    assert address is None or not ipaddress.IPv4Address(address).is_loopback, address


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
        raise SystemExit(f"{failures} startup address tests failed")
    print(f"{len(TESTS)} startup address tests passed")
