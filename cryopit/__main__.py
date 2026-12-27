"""`python -m cryopit`: start the server.

`python -m cryopit --open` is what Start CryoPit runs on every system: it also
opens CryoPit in the browser once it answers, and if CryoPit is already
running or starting it only opens it. The port and data folder come from the same settings
the server uses (environment, then .env), so the address opened is always the
one being served.
"""
import argparse
import contextlib
import errno
import json
import logging
import os
import signal
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

from . import __version__, backup_folder, make_app
from .storage_lifecycle import hold_running_mark
from .config import (AUTH_HEADER, CAMPAIGN, DATA_DIR, DEV_USER, ENABLE_BACKUP,
                     ENABLE_EDIT, ENABLE_HSTS, HEIC_CONCURRENCY, HOST, PORT,
                     THREADS, TRUST_PROXY_AUTH)

# A server bound to every interface or to loopback is reached on this machine
# at 127.0.0.1 and shown as localhost; one bound to a single address is
# reached at that address.
_LOOPBACK_OR_ANY = {"0.0.0.0", "::", "127.0.0.1", "localhost", "::1"}


def _host_for_url(host):
    return f"[{host}]" if ":" in host else host


PROBE = f"http://{'127.0.0.1' if HOST in _LOOPBACK_OR_ANY else _host_for_url(HOST)}:{PORT}/healthz"
URL = f"http://{'localhost' if HOST in _LOOPBACK_OR_ANY else _host_for_url(HOST)}:{PORT}"
# Bound to every interface, CryoPit can be opened from phones and other
# computers on the network, but "http://0.0.0.0:8502" opens nowhere, so the
# startup summary shows the address they can use (_serving_lines()).
_ANY = {"0.0.0.0", "::"}
# No proxy for a request to this machine: a system HTTP proxy would answer
# for, or refuse, an address that only means something locally.
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _cryopit_answers():
    try:
        with _direct.open(PROBE, timeout=1) as resp:
            return json.load(resp).get("service") == "cryopit"
    except Exception:
        return False


def _answers_within(seconds):
    until = time.monotonic() + seconds
    while not _cryopit_answers():
        if time.monotonic() >= until:
            return False
        time.sleep(0.5)
    return True


def _open_when_ready():
    if _answers_within(60):
        webbrowser.open(URL)
    else:
        print(f"\nCryoPit did not answer within a minute; open {URL} once it does.")


def _port_error(e):
    """A clear message for a port that cannot be used, or None."""
    if e.errno == errno.EADDRINUSE:
        return SystemExit(
            f"\nPort {PORT} is already in use by another program.\n"
            f"Stop that program, or give CryoPit another port: add the line\n"
            f"  CRYOPIT_PORT={PORT + 1}\n"
            f"to the .env file in the CryoPit folder."
        )
    if e.errno == errno.EACCES and PORT < 1024:
        return SystemExit(
            f"\nPermission denied binding port {PORT}: ports below 1024 need "
            f"administrator rights.\nUse an unprivileged port instead, such as "
            f"CRYOPIT_PORT=8502."
        )
    return None


def _preflight_bind():
    """Try binding HOST:PORT before handing off to the real server, so a
    port conflict produces one clear CryoPit message on BOTH serving paths.
    (Flask's dev server prints its own generic text and exits internally,
    which would bypass the OSError handler below.) Any error other than
    in-use/permission is ignored here and left to the real server to report.
    """
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # On macOS/Linux a port keeps TIME_WAIT entries for up to a minute after a
    # server that handled requests stops. A plain bind fails during that
    # window, so restarting CryoPit right after stopping it was refused with
    # "is another CryoPit instance running?" when nothing was. SO_REUSEADDR
    # (which Waitress itself sets) ignores TIME_WAIT but still fails against
    # a live listener, so a real conflict is still caught. Not on Windows:
    # there it would let the probe bind over a running server, and Windows
    # already permits binding over TIME_WAIT without it.
    if os.name != "nt":
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        probe.bind((HOST, PORT))
    except OSError as e:
        problem = _port_error(e)
        if problem:
            raise problem
    finally:
        probe.close()


def _network_address():
    """This computer's IPv4 address on its network, or None without one.

    Connecting a UDP socket only asks the system which interface it would
    route through; nothing is sent. 192.0.2.1 is reserved for documentation
    (RFC 5737), so no real host is involved.
    """
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))
        address = probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()
    return None if address.startswith("127.") or address == "0.0.0.0" else address


def _in_container():
    """Docker and Podman leave these files; the address a container sees is
    its own, not the one phones reach it at."""
    return os.path.exists("/.dockerenv") or os.path.exists("/run/.containerenv")


def _serving_lines():
    """Where CryoPit can be opened, for the startup summary."""
    if HOST not in _ANY:
        return [URL]
    if _in_container():
        return [f"port {PORT} of this container: open the host's address and published port"]
    address = _network_address()
    return [f"{URL} on this computer",
            f"http://{address}:{PORT} on phones and computers on this network" if address
            else "no network address found: is this computer on a network?"]


def _one_log_handler(app):
    """Send every log line through one handler, in one format.

    Flask gives the app's logger a handler of its own, and Waitress's serve()
    calls logging.basicConfig(), which adds another on the root logger, so
    each CryoPit error reached both and was printed twice, in two formats.
    Configuring the root logger first makes Waitress's call do nothing, and
    without Flask's handler the app's records reach that one handler alone.
    """
    from flask.logging import default_handler
    app.logger.removeHandler(default_handler)
    logging.basicConfig(format="[%(asctime)s] %(levelname)s in %(name)s: %(message)s")


def _stop_like_control_c():
    """Told to stop (docker stop, systemctl stop, the window closed), finish what is
    under way first, as after Control-C. Otherwise the system ends CryoPit in the
    middle of it, and in a container, where it is process 1, only by force."""
    def stop(*_):
        raise SystemExit(0)     # Waitress waits up to 5 s for what is under way
    for name in ("SIGTERM", "SIGHUP"):
        which = getattr(signal, name, None)         # Windows has no SIGHUP
        if which and signal.getsignal(which) == signal.SIG_DFL:     # nohup ignores it: leave that
            signal.signal(which, stop)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m cryopit", description="Start CryoPit.")
    parser.add_argument("--open", action="store_true",
                        help="also open CryoPit in the browser; if it is already running, only open it")
    args = parser.parse_args(argv)
    # Into a log rather than a window, Python keeps back what is printed until
    # there is a lot of it: docker logs and journalctl showed nothing.
    with contextlib.suppress(AttributeError):       # no output at all, or a test's own
        sys.stdout.reconfigure(line_buffering=True)

    _stop_like_control_c()
    alone = hold_running_mark(DATA_DIR)
    # Start pressed twice: the first may need a moment before it answers.
    if args.open and _answers_within(0 if alone else 5):
        print(f"CryoPit is already running. Opening {URL}")
        webbrowser.open(URL)
        return
    if alone:
        _preflight_bind()   # before make_app(), which clears what was left half done
    app = make_app()        # refuses when not alone
    _one_log_handler(app)
    if ENABLE_BACKUP and ENABLE_EDIT and not TRUST_PROXY_AUTH:
        backup_folder.start()
    print(f"CryoPit v{__version__} · campaign {CAMPAIGN}")
    print(f"  data     : {DATA_DIR}")
    print(f"  edit     : {'enabled' if ENABLE_EDIT else 'disabled'}")
    if TRUST_PROXY_AUTH:
        print(f"  auth     : trusted proxy header {AUTH_HEADER}")
    else:
        print(f"  auth     : shared local identity {DEV_USER!r}")
        if HOST not in {"127.0.0.1", "localhost", "::1"}:
            print("  WARNING  : authentication is disabled on a non-loopback address;")
            print("             every visitor is the same owner and can access the same pits.")
    if ENABLE_HSTS:
        print("  HTTPS    : HSTS enabled; expose CryoPit only through HTTPS")
    first, *more = _serving_lines()
    print(f"  serving  : {first}")
    for line in more:
        print(f"             {line}")
    print(
        f"  workers  : {THREADS} HTTP threads · "
        f"HEIC {HEIC_CONCURRENCY} · profiles 1"
    )
    if args.open:
        print(f"\nOpening {URL} in your browser. To stop CryoPit, close this window.")
        threading.Thread(target=_open_when_ready, daemon=True).start()
    try:
        try:
            from waitress import serve
        except ImportError:
            serve = None
        if serve is not None:
            serve(app, host=HOST, port=PORT, threads=THREADS)
        else:
            print("  (waitress not installed — falling back to Flask's dev server;"
                  " pip install waitress for field use)")
            app.run(host=HOST, port=PORT)
    except KeyboardInterrupt:
        pass   # Waitress returns on Control-C; Flask's dev server raises
    except OSError as e:
        # Bind failures get a human answer instead of a traceback.
        raise _port_error(e) or e
    with contextlib.suppress(OSError):      # its window may be gone
        print("\nCryoPit stopped.")


if __name__ == "__main__":
    main()
