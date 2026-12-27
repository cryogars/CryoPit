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


def test_a_setting_left_blank_is_not_set():
    # CRYOPIT_HOST= opened CryoPit to the whole network, CRYOPIT_DEV_USER= made
    # every page an error, and CRYOPIT_ENABLE_EDIT= turned editing off.
    names = sorted(line.split("=")[0].lstrip("#") for example in (".env.example", ".env.production.example")
                   for line in (ROOT / example).read_text().splitlines()
                   if line.lstrip("#").startswith("CRYOPIT_"))
    show = ("print([getattr(c, n) for n in sorted(vars(c)) if n[0].isupper()"
            " and n.isupper() and n not in ('SECRET_KEY', 'APP_DIR')])")
    tmp, app = _app()
    try:
        rc, unset = _settings(app, show)
        assert rc == 0, unset
        for blank in ("", '"  "'):
            (app / ".env").write_text("".join(f"{name}={blank}\n" for name in names))
            assert _settings(app, "c.validate_config(); " + show) == (0, unset)
        rc, out = _settings(app, "print(c.HOST, c.DEV_USER, c.ENABLE_EDIT, c.ENABLE_BACKUP, c.TRUST_PROXY_AUTH)")
        assert out == "127.0.0.1 local True True False", out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_true_or_false_and_nothing_else():
    # CRYOPIT_TRUST_PROXY_AUTH=ture counted as false: a server without sign-in.
    tmp, app = _app()
    try:
        for name, value, said in (("CRYOPIT_TRUST_PROXY_AUTH", "ture", "'ture'"),
                                  ("CRYOPIT_ENABLE_BACKUP", "flase", "'flase'"),
                                  ("CRYOPIT_ENABLE_EDIT", "2", "'2'")):
            rc, out = _settings(app, "print('read')", **{name: value})
            assert rc == 1 and f"{name} must be true or false (got {said})." in out, out
        for value, read in (("Yes", True), (" on ", True), ("1", True), ("FALSE", False), ("off", False), ("0", False)):
            rc, out = _settings(app, "print(c.ENABLE_BACKUP)", CRYOPIT_ENABLE_BACKUP=value)
            assert (rc, out) == (0, str(read)), (value, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_a_name_with_a_slip_in_it_is_mentioned():
    tmp, app = _app("CRYOPIT_ENABLEBACKUP=false\nCRYOPIT_DB_PATH=/elsewhere/x.db\nCRYOPIT_PYTHON=/usr/bin/python3\n")
    try:
        rc, out = _settings(app, "c.validate_config(); print(c.ENABLE_BACKUP)")
        assert rc == 0 and out.splitlines()[0] == "True", out
        assert out.splitlines()[1:] == [
            "CRYOPIT_DB_PATH is not a setting, so it does nothing.",
            "CRYOPIT_ENABLEBACKUP is not a setting, so it does nothing. Did you mean CRYOPIT_ENABLE_BACKUP?"], out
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
        assert "CRYOPIT_SECRET_KEY" in out and "CRYOPIT_ALLOWED_HOSTS" in out, out
        assert rc != 0
        filled = (text.replace("CHANGE_ME_TO_AT_LEAST_32_RANDOM_CHARACTERS", "x" * 40)
                      .replace("CHANGE_ME_TO_THE_PUBLIC_NAME", "cryopit.example.edu"))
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
