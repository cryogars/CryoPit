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


def test_posix_entry_points_are_executable_lf_scripts():
    for rel in ("install.sh", "macOS/Install CryoPit.command", "Linux/install.sh",
                "templates/start.sh", "templates/backup.sh"):
        f = INSTALL / rel
        assert os.access(f, os.X_OK), f"{rel} must be executable"
        assert b"\r\n" not in f.read_bytes(), f"{rel} must use LF line endings"
        assert subprocess.run(["bash", "-n", str(f)]).returncode == 0, rel


def test_windows_files_use_crlf():
    """cmd.exe can fail to find labels such as :failed in an LF-only file."""
    for f in (INSTALL / "Windows").iterdir():
        data = f.read_bytes()
        assert data.count(b"\n") == data.count(b"\r\n") > 0, f.name
    attrs = (ROOT / ".gitattributes").read_text()
    assert "*.bat text eol=crlf" in attrs and "*.bat.template text eol=crlf" in attrs


def test_installers_accept_only_supported_pythons_preferring_312():
    sh = (INSTALL / "install.sh").read_text()
    bat = (INSTALL / "Windows/Install CryoPit.bat").read_text()
    assert "for v in 3.12 3.13 3.14 3.11; do" in sh
    assert "(3,11) <= sys.version_info[:2] <= (3,14)" in sh
    assert "for %%V in (3.12 3.13 3.14 3.11) do" in bat
    assert "3.15" not in re.sub(r"(?m)^\s*(#|rem ).*$", "", sh + bat)   # only in comments


def test_launcher_templates_point_at_the_app_and_keep_data_separate():
    for f in [INSTALL / "templates/start.sh", INSTALL / "templates/backup.sh",
              *(INSTALL / "Windows").glob("*.template")]:
        text = f.read_text()
        assert "__APP__" in text, f.name
        assert "CRYOPIT_DB_PATH" in text and "CRYOPIT_EXPORT_DIR" in text, f.name
    assert "curl -" not in (INSTALL / "templates/start.sh").read_text()   # minimal Linux has no curl


def test_launchers_follow_cryopit_port_and_name_no_one_platform():
    # The Windows launcher hardcoded 8502, so with CRYOPIT_PORT set it waited
    # on and opened the wrong address. The shared bash launchers run on Linux
    # too, so they must not tell the reader "this Mac".
    win = (INSTALL / "Windows/Start CryoPit.bat.template").read_text()
    assert "8502/" not in win and "8502'" not in win, "Windows launcher hardcodes the port"
    assert 'if defined CRYOPIT_PORT set "CP_PORT=%CRYOPIT_PORT%"' in win
    assert "127.0.0.1:%CP_PORT%/healthz" in win and "localhost:%CP_PORT%" in win
    assert "${CRYOPIT_PORT:-8502}" in (INSTALL / "templates/start.sh").read_text()
    for name in ("start.sh", "backup.sh"):
        assert "this Mac" not in (INSTALL / "templates" / name).read_text(), name


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("PASS", fn.__name__)
    print(f"{len(fns)} installer tests passed")
