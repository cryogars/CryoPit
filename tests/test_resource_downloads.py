"""Where a file for sending is made, and that it does not stay."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="cryopit-resource-downloads-"))
os.environ["CRYOPIT_DATA_DIR"] = str(TMP)
sys.path.insert(0, str(ROOT))

from cryopit.download_staging import (cleanup_staged_zip, create_staged_zip_path,
                                      staging_dir, sweep_staged_downloads)


def test_each_file_has_a_place_of_its_own_and_goes():
    one, other = create_staged_zip_path(), create_staged_zip_path()
    assert one != other and one.parent == other.parent == staging_dir()
    assert one.name.endswith(".zip.part") and one.is_file()
    cleanup_staged_zip(one)
    assert not one.exists() and other.exists()
    cleanup_staged_zip(one)                 # twice does no harm
    cleanup_staged_zip(other)


def test_startup_sweep_removes_only_cryopit_download_parts():
    root = staging_dir()
    stale_a = root / "download-old-a.zip.part"
    stale_b = root / "download-old-b.zip.part"
    unrelated = root / "keep-me.txt"
    stale_a.write_bytes(b"a")
    stale_b.write_bytes(b"b")
    unrelated.write_bytes(b"keep")
    removed = sweep_staged_downloads()
    assert removed == 2
    assert not stale_a.exists() and not stale_b.exists()
    assert unrelated.read_bytes() == b"keep"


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
        raise SystemExit(f"{failures} resource download tests failed")
    print(f"{len(TESTS)} resource download tests passed")
