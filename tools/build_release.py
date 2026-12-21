"""Build the release downloads, one ZIP per kind of computer.

    python3 tools/build_release.py

Reads the version from cryopit/__init__.py and builds from its tag,
v<version>, so nothing uncommitted reaches a download. Writes to dist/:

    CryoPit-<version>-macOS.zip     the tagged source, with only install/macOS
    CryoPit-<version>-Windows.zip   the same, with only install/Windows
    CryoPit-<version>-Linux.zip     the same, with only install/Linux
    SHA256SUMS.txt

Each ZIP unzips to one folder, CryoPit-<version>. The same tag always gives
the same bytes. Each ZIP is then checked against the tag: every file but the
other installers, with the same content, the installer executable on macOS
and Linux, and Windows line endings in the Windows batch files.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
SYSTEMS = ("macOS", "Windows", "Linux")


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True,
                          capture_output=True).stdout


def version_in(text: str) -> str:
    return re.search(r'^__version__ = "([^"]+)"', text, re.M).group(1)


def build(tag: str, folder: str, system: str) -> Path:
    out = DIST / f"{folder}-{system}.zip"
    others = [f":(exclude)install/{s}" for s in SYSTEMS if s != system]
    git("archive", "--format=zip", f"--prefix={folder}/", "-o", str(out), tag, "--", ".", *others)
    return out


def check(zip_path: Path, tag: str, folder: str, system: str, version: str) -> None:
    def fail(why: str) -> None:
        sys.exit(f"{zip_path.name}: {why}")

    expected = {
        name for name in git("ls-tree", "-r", "--name-only", "-z", tag).decode().split("\0")
        if name and not any(name.startswith(f"install/{s}/") for s in SYSTEMS if s != system)
    }
    with zipfile.ZipFile(zip_path) as z:
        files = {i.filename[len(folder) + 1:]: i for i in z.infolist() if not i.is_dir()}
        if any(not i.filename.startswith(folder + "/") for i in z.infolist()):
            fail(f"a file outside {folder}/")
        if set(files) != expected:
            fail(f"missing {sorted(expected - set(files))[:5]}, extra {sorted(set(files) - expected)[:5]}")
        for name, info in files.items():
            data = z.read(info)
            # Git writes .bat files with Windows line endings (.gitattributes).
            if data.replace(b"\r\n", b"\n") != git("show", f"{tag}:{name}").replace(b"\r\n", b"\n"):
                fail(f"{name} differs from {tag}")
            if name.endswith(".bat") and b"\n" in data.replace(b"\r\n", b""):
                fail(f"{name} lacks Windows line endings")
            if name.startswith(f"install/{system}/") and system != "Windows" \
                    and not (info.external_attr >> 16) & 0o111:
                fail(f"{name} is not executable")
        if version_in(z.read(f"{folder}/cryopit/__init__.py").decode()) != version:
            fail(f"cryopit/__init__.py is not {version}")
        if not any(n.startswith(f"install/{system}/") for n in files):
            fail(f"no installer for {system}")


def main() -> None:
    version = version_in((ROOT / "cryopit" / "__init__.py").read_text(encoding="utf-8"))
    tag, folder = f"v{version}", f"CryoPit-{version}"
    if subprocess.run(["git", "-C", str(ROOT), "rev-parse", "-q", "--verify", f"refs/tags/{tag}"],
                      capture_output=True).returncode:
        sys.exit(f"There is no tag {tag}. Tag the release commit first:\n"
                 f"    git tag -a {tag} -m \"CryoPit {version}\"")
    if version_in(git("show", f"{tag}:cryopit/__init__.py").decode()) != version:
        sys.exit(f"{tag} is not version {version} in cryopit/__init__.py.")

    DIST.mkdir(exist_ok=True)
    sums = []
    for system in SYSTEMS:
        out = build(tag, folder, system)
        check(out, tag, folder, system, version)
        sums.append(f"{hashlib.sha256(out.read_bytes()).hexdigest()}  {out.name}\n")
        print(f"{out.relative_to(ROOT)}  {out.stat().st_size / 1e6:.1f} MB  checked")
    (DIST / "SHA256SUMS.txt").write_text("".join(sums), encoding="utf-8")
    print(f"dist/SHA256SUMS.txt\nBuilt CryoPit {version} from {tag}.")


if __name__ == "__main__":
    main()
