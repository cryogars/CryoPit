"""One-click installers: the files a user double-clicks stay runnable.

Run end to end by hand on macOS and in a clean Linux container (no curl);
the Windows installer cannot run here, so its structure is checked instead.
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
    # The installers write "<launcher name>" from "<launcher name>.template"
    # beside them, so a renamed launcher must keep its template in step.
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


def test_launcher_templates_point_at_the_app_and_keep_data_separate():
    for f in [*POSIX_TEMPLATES, *(INSTALL / "Windows").glob("*.template")]:
        text = f.read_text()
        assert "__APP__" in text, f.name
        assert "CRYOPIT_DB_PATH" in text and "CRYOPIT_EXPORT_DIR" in text, f.name
    assert "curl -" not in (INSTALL / "Linux/start-cryopit.sh.template").read_text()  # minimal Linux has no curl


def test_launchers_use_their_own_platform_and_follow_cryopit_port():
    # The Windows launcher hardcoded 8502, so with CRYOPIT_PORT set it waited
    # on and opened the wrong address. Each launcher now serves one platform.
    win = (INSTALL / "Windows/Start CryoPit.bat.template").read_text()
    assert "8502/" not in win and "8502'" not in win, "Windows launcher hardcodes the port"
    assert 'if defined CRYOPIT_PORT set "CP_PORT=%CRYOPIT_PORT%"' in win
    assert "127.0.0.1:%CP_PORT%/healthz" in win and "localhost:%CP_PORT%" in win
    mac = (INSTALL / "macOS/Start CryoPit.command.template").read_text()
    linux = (INSTALL / "Linux/start-cryopit.sh.template").read_text()
    for text in (mac, linux):
        assert "${CRYOPIT_PORT:-8502}" in text and "uname" not in text
    assert "xdg-open" not in mac and 'open "$URL"' in mac
    assert "xdg-open" in linux and "this Mac" not in linux


def test_installer_writes_working_launchers_into_an_awkward_path():
    # Run the Linux installer's launcher-writing step for real: an app path
    # with a space and "&" (sed's "matched text") must arrive intact.
    import shutil
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="cryopit-installer-"))
    try:
        app = tmp / "R&D field" / "CryoPit"
        (app / "install").mkdir(parents=True)
        shutil.copytree(INSTALL / "Linux", app / "install/Linux")
        script = (app / "install/Linux/install.sh").read_text()
        # Only steps 3 and 4: skip Python discovery and package installation.
        step3 = script.index("# 3 and 4.")
        prelude = script[:script.index("# 1. A supported Python")]
        (app / "install/Linux/steps34.sh").write_text(prelude + script[step3:])
        data = tmp / "data"
        env = {**os.environ, "CRYOPIT_DATA_HOME": str(data), "CRYOPIT_NO_PAUSE": "1"}
        run = subprocess.run(["bash", str(app / "install/Linux/steps34.sh")], env=env,
                             capture_output=True, text=True)
        assert run.returncode == 0, run.stdout + run.stderr
        for name in ("start-cryopit.sh", "backup-cryopit.sh"):
            out = data / name
            assert os.access(out, os.X_OK), name
            assert f'APP="{app}"' in out.read_text(), name
            assert subprocess.run(["bash", "-n", str(out)]).returncode == 0, name
        assert (data / "exports").is_dir() and (data / "backups").is_dir()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("PASS", fn.__name__)
    print(f"{len(fns)} installer tests passed")
