"""Settings: one data folder, one .env, and the shipped examples are safe.

Each check starts a fresh Python against a scratch copy of the CryoPit folder
(the package linked in, its own .env), because settings are read once, at
import, from the environment and that folder's .env.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _app(env_text=None):
    tmp = Path(tempfile.mkdtemp(prefix="cryopit-settings-"))
    app = tmp / "CryoPit"
    app.mkdir()
    (app / "cryopit").symlink_to(ROOT / "cryopit")
    if env_text is not None:
        (app / ".env").write_text(env_text)
    return tmp, app


def _settings(app, code, cwd=None, **extra):
    """Run code after importing cryopit.config as c; returns (exit code, output)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("CRYOPIT_")}
    env.update(PYTHONPATH=str(app), HOME=str(app.parent / "home"),
               USERPROFILE=str(app.parent / "home"), **extra)
    run = subprocess.run([sys.executable, "-c", "import cryopit.config as c\n" + code],
                         cwd=cwd or app, env=env, capture_output=True, text=True)
    return run.returncode, (run.stdout + run.stderr).strip()


def test_one_setting_places_all_data_defaulting_to_home():
    tmp, app = _app()
    try:
        home = tmp / "home" / "CryoPit-data"
        rc, out = _settings(app, "print(c.DATA_DIR, c.DB_PATH, c.EXPORT_DIR, c.BACKUP_DIR, sep='|')")
        assert rc == 0, out
        assert out.split("|") == [str(home), str(home / "cryopit.db"),
                                  str(home / "exports"), str(home / "backups")], out
        # Reading the settings creates nothing; CryoPit makes the folder on use.
        assert not home.exists()

        (app / ".env").write_text("CRYOPIT_DATA_DIR=~/Field laptop/data\n")
        rc, out = _settings(app, "print(c.DB_PATH)")
        assert out == str(tmp / "home" / "Field laptop" / "data" / "cryopit.db"), out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_only_the_cryopit_folders_env_is_read_wherever_cryopit_starts():
    tmp, app = _app("CRYOPIT_PORT=8600\n")
    try:
        elsewhere = tmp / "elsewhere"
        elsewhere.mkdir()
        rc, out = _settings(app, "print(c.PORT)", cwd=elsewhere)
        assert (rc, out) == (0, "8600"), out
        # The environment still wins over a .env line.
        rc, out = _settings(app, "print(c.PORT)", CRYOPIT_PORT="8700")
        assert out == "8700", out
        # A .env in a parent folder (say ~/.env) used to be picked up when the
        # CryoPit folder had none: python-dotenv's search climbs upward.
        (app / ".env").unlink()
        (tmp / ".env").write_text("CRYOPIT_PORT=8999\n")
        rc, out = _settings(app, "print(c.PORT)")
        assert out == "8502", "a .env outside the CryoPit folder was read"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_removed_settings_have_no_effect():
    tmp, app = _app("CRYOPIT_API_PORT=9100\nCRYOPIT_DB_PATH=/elsewhere/x.db\n")
    try:
        rc, out = _settings(app, "print(c.PORT, c.DB_PATH)")
        assert out == f"8502 {tmp / 'home' / 'CryoPit-data' / 'cryopit.db'}", out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _uncommented(path):
    return "".join(line[1:] if line.startswith("#CRYOPIT_") else line
                   for line in path.read_text().splitlines(keepends=True))


def test_local_example_uncommented_in_full_refuses_a_public_secret():
    # Its SSO secret was a 42-character sentence that passed the length check,
    # and uncommenting the whole file switched SSO on (the second of two
    # CRYOPIT_TRUST_PROXY_AUTH lines won), so CryoPit ran with a published
    # secret and forgeable CSRF tokens.
    example = ROOT / ".env.example"
    assert example.read_text().count("CRYOPIT_TRUST_PROXY_AUTH=") == 1
    tmp, app = _app(_uncommented(example))
    try:
        rc, out = _settings(app, "c.validate_config()")
        assert rc != 0 and "CHANGE_ME" in out and "CRYOPIT_SECRET_KEY" in out, out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_production_example_is_refused_until_filled_in_then_accepted():
    text = (ROOT / ".env.production.example").read_text()
    tmp, app = _app(text)
    try:
        rc, out = _settings(app, "c.validate_config()")
        for name in ("CRYOPIT_RESEARCH_GROUP", "CRYOPIT_INSTITUTION", "CRYOPIT_SECRET_KEY"):
            assert name in out, (name, out)
        assert rc != 0
        filled = text.replace("CHANGE_ME_TO_AT_LEAST_32_RANDOM_CHARACTERS", "x" * 40).replace(
            "CHANGE_ME", "Test group")
        (app / ".env").write_text(filled)
        rc, out = _settings(app, "c.validate_config(); print(c.DATA_DIR, c.ATTACHMENT_MAX_MB)")
        assert (rc, out) == (0, "/srv/cryopit/data 25"), out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("PASS", fn.__name__)
    print(f"{len(fns)} settings tests passed")
