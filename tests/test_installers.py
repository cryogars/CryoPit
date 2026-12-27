"""One-click installers: the files a user double-clicks stay runnable.

The macOS and Linux Start files, and the installers' choice of
Python and environment, are run for real here. The full Linux installer runs
in a clean container in linux_installer_docker.sh; the Windows files cannot
run here, so their structure is checked instead.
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
LAUNCHERS = ROOT / "cryopit" / "launchers"
POSIX_TEMPLATES = sorted([*LAUNCHERS.glob("*.command.template"), *LAUNCHERS.glob("*.sh.template")])
WIN_TEMPLATES = sorted(LAUNCHERS.glob("*.bat.template"))
STEP1 = "# 1. The Python to build"   # where each POSIX installer's step 1 starts


def test_install_folder_holds_only_the_three_os_folders_each_with_only_its_installer():
    # The Start templates used to sit beside each installer. Named
    # "Start CryoPit.command.template", it was the file a user double-clicked
    # after installing, and macOS opened it as a document in Pages. Their
    # sources now live in cryopit/launchers/, where nobody browses.
    shown = sorted(p.name for p in INSTALL.iterdir() if not p.name.startswith("."))
    assert shown == ["Linux", "Windows", "macOS"], shown
    for installer in (MAC_INSTALLER, LINUX_INSTALLER, WIN_INSTALLER):
        files = [p.name for p in installer.parent.iterdir() if not p.name.startswith(".")]
        assert files == [installer.name], files


def test_each_template_is_written_by_its_own_installer():
    # Each installer writes cryopit/launchers/<launcher name>.template to
    # <launcher name> in the CryoPit folder, so a renamed launcher must keep
    # its template in step.
    templates = sorted(p.name for p in LAUNCHERS.glob("*.template"))
    assert len(templates) == 3, templates
    for installer, name in ((MAC_INSTALLER, "Start CryoPit.command"), (LINUX_INSTALLER, "start-cryopit.sh"),
                            (WIN_INSTALLER, "Start CryoPit.bat")):
        text = installer.read_text()
        assert "cryopit/launchers/" in text or "cryopit\\launchers\\" in text, installer.name
        assert name in text and f"{name}.template" in templates, (installer.name, name)


def test_installers_load_the_figure_too():
    # The first time Matplotlib is loaded it lists the computer's fonts: 20 s on
    # some Macs. That is part of installing, not of saving the first pit.
    for installer in (MAC_INSTALLER, LINUX_INSTALLER, WIN_INSTALLER):
        assert '-c "import cryopit.web, cryopit.plot; ' in installer.read_text(), installer.name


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
    for f in [WIN_INSTALLER, *WIN_TEMPLATES]:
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


def test_installers_read_cryopit_python_from_env_as_cryopit_does():
    # The installer runs before CryoPit's environment exists, so it reads .env
    # with its own few lines of sed. They must agree with python-dotenv, which
    # CryoPit uses, or a value written one way would be read another.
    from dotenv import dotenv_values
    import tempfile
    lines = [
        "CRYOPIT_PYTHON=/opt/py/bin/python3.12\n",
        "CRYOPIT_PYTHON = /opt/py/bin/python3.12\n",
        "  export CRYOPIT_PYTHON=/opt/py/bin/python3.12\n",
        'CRYOPIT_PYTHON="/Users/me/R&D field/py/bin/python"\n',
        "CRYOPIT_PYTHON='/Users/me/my py/bin/python'  # pyenv\n",
        "CRYOPIT_PYTHON=/opt/py/bin/python3.12   # mine\n",
        "CRYOPIT_PYTHON=/opt/py/bin/python3.12\r\n",
        "CRYOPIT_PYTHON=~/miniforge3/envs/cryopit/bin/python\n",
        "#CRYOPIT_PYTHON=/nope\n",
        "CRYOPIT_PYTHON=\n",
        "CRYOPIT_PYTHON=/first\nCRYOPIT_PYTHON=/second\n",
        "CRYOPIT_PYTHONX=/nope\nXCRYOPIT_PYTHON=/nope\n",
        "CRYOPIT_PORT=8600\n",
        "CRYOPIT_PYTHON=python3.13\n",
    ]
    with tempfile.TemporaryDirectory() as tmp:
        env = Path(tmp) / ".env"
        for installer in (MAC_INSTALLER, LINUX_INSTALLER):
            func = re.search(r"(?ms)^env_value\(\) \{.*?^\}\n", installer.read_text()).group(0)
            for text in lines:
                env.write_bytes(text.encode())
                want = dotenv_values(env).get("CRYOPIT_PYTHON") or ""
                got = subprocess.run(["bash", "-c", func + 'env_value CRYOPIT_PYTHON "$1"', "-", str(env)],
                                     capture_output=True, text=True).stdout.rstrip("\n")
                assert got == want, (installer.name, text, got, want)


def _real(python):
    """The interpreter a command really runs: links and pyenv shims resolved."""
    run = subprocess.run([python, "-c", "import os, sys; print(os.path.realpath(sys.executable))"],
                         capture_output=True, text=True)
    return run.stdout.strip() if run.returncode == 0 else None


def _another_supported_python(than):
    """A supported Python other than `than`, to show a changed setting takes
    effect; None when this machine has only the one. One that cannot build an
    environment does not count: Ubuntu's own, until python3-venv is installed."""
    import glob
    import shutil
    names = [f"python3.{m}" for m in (11, 12, 13, 14)]
    found = [shutil.which(n) for n in names] + ["/usr/bin/python3"]
    for prefix in ("/opt/homebrew/bin", "/usr/local/bin"):
        found += [f"{prefix}/{n}" for n in names]
    found += sorted(glob.glob(os.path.expanduser("~/.pyenv/versions/3.1[1-4]*/bin/python3")))
    for c in found:
        if c and os.access(c, os.X_OK) and _real(c) not in (None, _real(than)) and subprocess.run(
                [c, "-c", "import sys, venv, ensurepip; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,14)))"],
                capture_output=True).returncode == 0:
            return c
    return None


def _python_choice(installer, app, dotenv=None, setting=None):
    """Run an installer's steps 1 and 2 up to installing packages (which would
    need the internet) in a scratch CryoPit folder."""
    script = installer.read_text()
    steps = script[:script.index('echo "Installing packages')] + 'echo "ENVIRONMENT READY"\n'
    (installer.parent / "steps.sh").write_text(steps)   # beside it: it finds the CryoPit folder from there
    (app / ".env").write_text(dotenv or "")
    env = {k: v for k, v in os.environ.items() if k != "CRYOPIT_PYTHON"}
    env["CRYOPIT_NO_PAUSE"] = "1"
    if setting is not None:
        env["CRYOPIT_PYTHON"] = setting
    run = subprocess.run(["bash", str(installer.parent / "steps.sh")], env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)
    return run.returncode, run.stdout


def test_cryopit_python_is_used_as_given_or_the_install_stops():
    # CRYOPIT_PYTHON names the Python CryoPit's environment is built from:
    # pyenv's, Conda's, any. It is never a hint: a wrong one stops the install
    # rather than quietly building from whatever a search finds instead.
    import shutil
    import sys
    import tempfile
    base = sys._base_executable            # the Python behind this test's environment
    other = _another_supported_python(base)
    for installer in (MAC_INSTALLER, LINUX_INSTALLER):
        tmp = Path(tempfile.mkdtemp(prefix="cryopit-python-"))
        try:
            app = tmp / "R&D field" / "CryoPit"
            (app / "install/x").mkdir(parents=True)
            here = app / "install/x" / installer.name
            venv_base = lambda: subprocess.run(   # noqa: E731
                [str(app / ".venv/bin/python"), "-c", "import os, sys; print(os.path.realpath(sys._base_executable))"],
                capture_output=True, text=True).stdout.strip()
            shutil.copy(installer, here)

            rc, out = _python_choice(here, app, dotenv=f'CRYOPIT_PYTHON="{base}"  # mine\n')
            assert rc == 0 and "ENVIRONMENT READY" in out and f"Installing CryoPit in {app}\n" in out, out
            shown = re.search(r"^Python: 3\.1[1-4]\.\d+ at (.+)$", out, re.M)   # the real interpreter, not a shim
            assert shown and os.path.realpath(shown.group(1)) == _real(base), out
            assert venv_base() == _real(base), (venv_base(), base)
            mark = app / ".venv" / "kept"
            mark.write_text("")

            rc, out = _python_choice(here, app, dotenv=f"CRYOPIT_PYTHON={base}\n")
            assert rc == 0 and mark.exists() and "Rebuilding" not in out, out

            # The environment wins over .env, as for every CryoPit setting.
            rc, out = _python_choice(here, app, dotenv=f"CRYOPIT_PYTHON={base}\n", setting=str(tmp / "no-python"))
            assert rc == 1 and "INSTALL STOPPED: CRYOPIT_PYTHON (set in the environment)" in out, out
            assert "which cannot be run" in out and mark.exists(), out

            old = tmp / "python3.10"   # answers like a real Python 3.10
            old.write_text('#!/bin/sh\ncase "$2" in *print*) echo 3.10.14 ;; *) exit 1 ;; esac\n')
            old.chmod(0o755)
            rc, out = _python_choice(here, app, dotenv=f"CRYOPIT_PYTHON={old}\n")
            assert rc == 1 and f"(set in {app}/.env) is Python 3.10.14; CryoPit needs 3.11 to 3.14" in out, out
            assert mark.exists(), out

            if other is None:
                print("  (only one supported Python here: not checking a changed CRYOPIT_PYTHON)")
                continue
            rc, out = _python_choice(here, app, dotenv=f"CRYOPIT_PYTHON={other}\n")
            assert rc == 0 and "Rebuilding CryoPit's environment" in out and not mark.exists(), out
            assert venv_base() == _real(other), (venv_base(), other)

            # Unset again: a working environment is kept, whatever built it.
            mark.write_text("")
            rc, out = _python_choice(here, app)
            assert rc == 0 and mark.exists() and "Rebuilding" not in out, out
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def test_a_folder_python_cannot_work_in_is_named_before_anything_is_made():
    # "Field 12/27" in Finder is "Field 12:27" to every program, and Python's
    # own words were "contains the PATH separator".
    import shutil
    import tempfile
    for installer, shown in ((MAC_INSTALLER, "has a / in its name"), (LINUX_INSTALLER, "has a : in its name")):
        tmp = Path(tempfile.mkdtemp(prefix="cryopit-colon-"))
        try:
            app = tmp / "Field 12:27" / "CryoPit"
            (app / "install/x").mkdir(parents=True)
            shutil.copy(installer, app / "install/x" / installer.name)
            rc, out = _python_choice(app / "install/x" / installer.name, app)
            assert rc == 1 and "INSTALL STOPPED" in out and shown in out and "Rename that folder" in out, out
            assert not (app / ".venv").exists(), out
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def test_windows_installer_uses_cryopit_python_as_given_or_stops():
    bat = WIN_INSTALLER.read_text()
    assert 'set "CP_PY=%CRYOPIT_PYTHON%"' in bat
    assert 'if "%%A"=="CRYOPIT_PYTHON" set "CP_PY=%%~B"' in bat
    # A line the batch reader cannot parse (spaces around =) stops the install
    # instead of being skipped for a search.
    assert 'CRYOPIT_PYTHON[ \t]*=[ \t]*[^ \t]" "%APP%\\.env" >nul && goto pythonunreadable' in bat
    for label in (":pythonunreadable", ":pythoncannotrun", ":pythonunsupported", ":havepython", ":search"):
        assert f"\n{label}\n" in bat, label
    assert '"%CP_PY%" -c "import sys" >nul 2>&1 || goto pythoncannotrun' in bat
    assert "(3,11) <= sys.version_info[:2] <= (3,14)))\" || goto pythonunsupported" in bat
    # The same question, "is .venv built from this Python?", in all three.
    same = {re.search(r'SAME_PY="?([^"\n]+)', f.read_text()).group(1)
            for f in (MAC_INSTALLER, LINUX_INSTALLER, WIN_INSTALLER)}
    assert len(same) == 1, same
    assert "!" not in same.pop()   # delayed expansion would eat it in the .bat


def test_start_only_runs_cryopit_from_its_own_folder():
    # Start holds no paths, port or browser logic: it runs CryoPit from the
    # folder it sits in, and CryoPit reads its settings (.env) for the port and
    # data folder. When Start worked the port out for itself it ignored one set
    # in .env and opened the wrong address.
    templates = {f.name: f.read_text() for f in LAUNCHERS.glob("*.template")}
    for name, text in templates.items():
        assert "-m cryopit --open" in text, name
        here = 'cd /d "%~dp0"' if name.endswith(".bat.template") else 'cd "$(dirname "$0")"'
        assert here in text, name
        for gone in ("__APP__", "CRYOPIT_", "8502", "powershell", "curl", "xdg-open", "open \"$"):
            assert gone not in text, (name, gone)
    ignored = (ROOT / ".gitignore").read_text()
    for name in templates:
        assert f"/{name.removesuffix('.template')}\n" in ignored, f"{name} is not git-ignored once installed"


def test_launchers_are_written_as_new_files_not_copied():
    # A copy keeps the download's mark (macOS quarantine, Windows Mark of the
    # Web), so Start would warn again on its first open (macOS) or on every
    # open (Windows). The installers write fresh files instead.
    bat = WIN_INSTALLER.read_text()
    assert 'type "%APP%\\cryopit\\launchers\\Start CryoPit.bat.template" > "%APP%\\Start CryoPit.bat"' in bat
    assert "copy /y" not in bat.lower() and "__APP__" not in bat
    for f in (MAC_INSTALLER, LINUX_INSTALLER):
        sh = f.read_text()
        assert 'cat "$APP/cryopit/launchers/$name.template" > "$APP/$name"' in sh, f.name
        assert "\ncp " not in sh and "\n  cp " not in sh, f.name


def test_a_quarantined_template_gives_an_unmarked_start_on_macos():
    import shutil
    import sys
    import tempfile
    if sys.platform != "darwin":
        return
    tmp = Path(tempfile.mkdtemp(prefix="cryopit-quarantine-"))
    try:
        app = tmp / "CryoPit"
        shutil.copytree(INSTALL / "macOS", app / "install/macOS")
        shutil.copytree(LAUNCHERS, app / "cryopit/launchers")
        for t in (app / "cryopit/launchers").iterdir():   # as unzipped from a download
            subprocess.run(["xattr", "-w", "com.apple.quarantine", "0083;00000000;Safari;", str(t)], check=True)
        script = (app / "install/macOS" / MAC_INSTALLER.name).read_text()
        step3 = script[:script.index(STEP1)] + script[script.index("# 3. Start, "):]
        (app / "install/macOS/step3.sh").write_text(step3)
        run = subprocess.run(["bash", str(app / "install/macOS/step3.sh")], capture_output=True, text=True,
                             env={**os.environ, "CRYOPIT_NO_PAUSE": "1", "DATA": str(tmp / "data")})
        assert run.returncode == 0, run.stdout + run.stderr
        start = app / "Start CryoPit.command"
        attrs = subprocess.run(["xattr", str(start)], capture_output=True, text=True).stdout
        assert "com.apple.quarantine" not in attrs, attrs
        assert os.access(start, os.X_OK)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _run_installed_start(folder, start):
    """Install Start into an awkward path and use it for real: the port and
    data folder are set only in that CryoPit folder's .env."""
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
        (app / "cryopit").symlink_to(ROOT / "cryopit")   # brings cryopit/launchers/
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
        step3 = script[:script.index(STEP1)] + script[script.index("# 3. Start, "):]
        (installer.parent / "step3.sh").write_text(step3)
        run = subprocess.run(["bash", str(installer.parent / "step3.sh")], env=env,
                             capture_output=True, text=True)
        assert run.returncode == 0, run.stdout + run.stderr
        assert os.access(app / start, os.X_OK), start

        def run(*command):
            return subprocess.run(command, cwd=app, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, timeout=120).stdout

        # The command of BACKUP_RESTORE.md, with the same data folder
        backup = (".venv/bin/python", "-m", "cryopit.ops", "backup")
        assert "nothing to back up" in run(*backup)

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

        again = run("bash", start)
        assert "already running" in again, again
        assert opened.read_text().split() == [f"http://localhost:{port}"] * 2

        out = run(*backup)
        assert "Backup created and verified" in out, out
        zips = list((data / "backups").glob("cryopit-*.zip"))
        assert len(zips) == 1 and str(zips[0]) in out, out
    finally:
        if server is not None:
            os.killpg(server.pid, signal.SIGTERM)
            server.wait(timeout=20)
        shutil.rmtree(tmp, ignore_errors=True)


def test_macos_start_works_from_an_awkward_path():
    _run_installed_start("macOS", "Start CryoPit.command")


def test_linux_start_works_from_an_awkward_path():
    _run_installed_start("Linux", "start-cryopit.sh")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("PASS", fn.__name__)
    print(f"{len(fns)} installer tests passed")
