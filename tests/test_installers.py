"""One-click installers: the files a user double-clicks stay runnable.

The macOS and Linux Start and Back up files are run for real here. The full
Linux installer runs in a clean container in linux_installer_docker.sh; the
Windows files cannot run here, so their structure is checked instead.
"""
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "install"
MAC_INSTALLER = INSTALL / "macOS/Install CryoPit.command"
LINUX_INSTALLER = INSTALL / "Linux/install.sh"
WIN_INSTALLER = INSTALL / "Windows/Install CryoPit.bat"
POSIX_TEMPLATES = sorted([*(INSTALL / "macOS").glob("*.template"),
                          *(INSTALL / "Linux").glob("*.template")])


def test_install_folder_holds_only_the_three_os_folders():
    # Each folder is self-contained: its installer plus the launcher
    # templates that installer writes. Nothing shared sits beside them.
    shown = sorted(p.name for p in INSTALL.iterdir() if not p.name.startswith("."))
    assert shown == ["Linux", "Windows", "macOS"], shown


def test_each_template_is_written_by_its_own_installer():
    # The installers copy "<launcher name>.template" beside them to
    # "<launcher name>" in the CryoPit folder, so a renamed launcher must keep
    # its template in step.
    for folder, installer, names in (
            ("macOS", MAC_INSTALLER, ("Start CryoPit.command", "Back up CryoPit.command")),
            ("Linux", LINUX_INSTALLER, ("start-cryopit.sh", "backup-cryopit.sh")),
            ("Windows", WIN_INSTALLER, ("Start CryoPit", "Back up CryoPit"))):
        text = installer.read_text()
        templates = sorted(p.name for p in (INSTALL / folder).glob("*.template"))
        assert len(templates) == len(names) == 2, (folder, templates)
        for name in names:
            assert name in text, (folder, name)
            assert any(t.startswith(name) for t in templates), (folder, name)


def test_posix_installers_are_executable_lf_scripts():
    for f in (MAC_INSTALLER, LINUX_INSTALLER, *POSIX_TEMPLATES):
        assert b"\r\n" not in f.read_bytes(), f"{f.name} must use LF line endings"
        assert subprocess.run(["bash", "-n", str(f)]).returncode == 0, f.name
    for f in (MAC_INSTALLER, LINUX_INSTALLER):
        assert os.access(f, os.X_OK), f"{f.name} must be executable"
    attrs = (ROOT / ".gitattributes").read_text()
    for pattern in ("*.sh", "*.command", "*.sh.template", "*.command.template"):
        assert f"{pattern} text eol=lf" in attrs, pattern


def test_windows_files_use_crlf():
    """cmd.exe can fail to find labels such as :failed in an LF-only file."""
    for f in (INSTALL / "Windows").iterdir():
        data = f.read_bytes()
        assert data.count(b"\n") == data.count(b"\r\n") > 0, f.name
    attrs = (ROOT / ".gitattributes").read_text()
    assert "*.bat text eol=crlf" in attrs and "*.bat.template text eol=crlf" in attrs


def test_installers_accept_only_supported_pythons_preferring_312():
    bat = WIN_INSTALLER.read_text()
    for f in (MAC_INSTALLER, LINUX_INSTALLER):
        sh = f.read_text()
        assert "for v in 3.12 3.13 3.14 3.11; do" in sh, f.name
        assert "(3,11) <= sys.version_info[:2] <= (3,14)" in sh, f.name
        assert "3.15" not in re.sub(r"(?m)^\s*#.*$", "", sh), f.name   # only in comments
    assert "for %%V in (3.12 3.13 3.14 3.11) do" in bat
    assert "3.15" not in re.sub(r"(?m)^\s*rem .*$", "", bat)


def test_installers_rebuild_a_half_made_environment():
    # On Debian/Ubuntu without python3-venv, "python3 -m venv" stops after
    # creating .venv but before pip. After "apt install python3-venv" the
    # rerun reused that .venv and failed with "check the internet connection".
    for f in (MAC_INSTALLER, LINUX_INSTALLER):
        sh = f.read_text()
        assert '"$APP/.venv/bin/python" -m pip --version' in sh, f.name
        assert 'if [ -e "$APP/.venv" ] && ! venv_ok; then' in sh, f.name
    bat = WIN_INSTALLER.read_text()
    assert '-m pip --version >nul 2>&1 || rmdir /s /q "%APP%\\.venv"' in bat


def test_launchers_only_run_cryopit_from_their_own_folder():
    # Start and Back up hold no paths, port or browser logic: they run CryoPit
    # from the folder they sit in, and CryoPit reads its settings (.env) for
    # the port and data folder. When the launchers worked the port out for
    # themselves they ignored one set in .env and opened the wrong address.
    templates = {f.name: f.read_text() for f in INSTALL.glob("*/*.template")}
    assert len(templates) == 6, sorted(templates)
    for name, text in templates.items():
        command = "-m cryopit --open" if name.lower().startswith("start") else "-m cryopit.ops backup"
        assert command in text, name
        here = 'cd /d "%~dp0"' if name.endswith(".bat.template") else 'cd "$(dirname "$0")"'
        assert here in text, name
        for gone in ("__APP__", "CRYOPIT_", "8502", "powershell", "curl", "xdg-open", "open \"$"):
            assert gone not in text, (name, gone)
    ignored = (ROOT / ".gitignore").read_text()
    for name in templates:
        assert f"/{name.removesuffix('.template')}\n" in ignored, f"{name} is not git-ignored once installed"


def test_windows_installer_copies_the_launchers_into_the_cryopit_folder():
    bat = WIN_INSTALLER.read_text()
    assert 'copy /y "%~dp0%%~T.bat.template" "%APP%\\%%~T.bat"' in bat
    assert "CRYOPIT_DATA_HOME" not in bat and "__APP__" not in bat


def _free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _run_installed_launchers(folder, start, backup):
    """Install the launchers into an awkward path and use them for real: the
    port and data folder are set only in that CryoPit folder's .env."""
    import json
    import shutil
    import signal
    import sys
    import tempfile
    import time
    import urllib.request
    tmp = Path(tempfile.mkdtemp(prefix="cryopit-installer-"))
    server = None
    try:
        app = tmp / "R&D field" / "CryoPit"
        (app / "install").mkdir(parents=True)
        shutil.copytree(INSTALL / folder, app / "install" / folder)
        (app / "cryopit").symlink_to(ROOT / "cryopit")
        venv_python = app / ".venv/bin/python"
        venv_python.parent.mkdir(parents=True)
        venv_python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        venv_python.chmod(0o755)
        port, data = _free_port(), tmp / "field data"
        (app / ".env").write_text(f"CRYOPIT_PORT={port}\nCRYOPIT_DATA_DIR={data}\n")
        opened = tmp / "opened.txt"
        browser = tmp / "browser"   # records what CryoPit opens instead of opening it
        browser.write_text(f'#!/bin/sh\necho "$1" >> "{opened}"\n')
        browser.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if k not in ("CRYOPIT_PORT", "CRYOPIT_DATA_DIR")}
        env.update(CRYOPIT_NO_PAUSE="1", BROWSER=str(browser), DATA=str(data))

        # The installer's step 3 alone: Python and packages are already here.
        installer = app / "install" / folder / (MAC_INSTALLER if folder == "macOS" else LINUX_INSTALLER).name
        script = installer.read_text()
        step3 = script[:script.index("# 1. A supported Python")] + script[script.index("# 3. Start and Back up"):]
        (installer.parent / "step3.sh").write_text(step3)
        run = subprocess.run(["bash", str(installer.parent / "step3.sh")], env=env,
                             capture_output=True, text=True)
        assert run.returncode == 0, run.stdout + run.stderr
        for name in (start, backup):
            assert os.access(app / name, os.X_OK), name

        def launch(name):
            return subprocess.run(["bash", str(app / name)], env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, timeout=120).stdout

        assert "nothing to back up" in launch(backup)

        server = subprocess.Popen(["bash", str(app / start)], env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  start_new_session=True)
        for _ in range(120):
            if opened.exists():
                break
            time.sleep(0.25)
        assert opened.read_text().split() == [f"http://localhost:{port}"], opened.read_text()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=2) as resp:
            assert json.load(resp)["service"] == "cryopit"
        assert (data / "cryopit.db").is_file(), "CryoPit did not use the data folder from .env"

        again = launch(start)
        assert "already running" in again, again
        assert opened.read_text().split() == [f"http://localhost:{port}"] * 2

        out = launch(backup)
        assert "Backup created and verified" in out, out
        zips = list((data / "backups").glob("cryopit-*.zip"))
        assert len(zips) == 1 and str(zips[0]) in out, out
    finally:
        if server is not None:
            os.killpg(server.pid, signal.SIGTERM)
            server.wait(timeout=20)
        shutil.rmtree(tmp, ignore_errors=True)


def test_macos_launchers_work_from_an_awkward_path():
    _run_installed_launchers("macOS", "Start CryoPit.command", "Back up CryoPit.command")


def test_linux_launchers_work_from_an_awkward_path():
    _run_installed_launchers("Linux", "start-cryopit.sh", "backup-cryopit.sh")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("PASS", fn.__name__)
    print(f"{len(fns)} installer tests passed")
