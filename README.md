# ❄ CryoPit

CryoPit is a snow-pit data logger that runs in the browser. It was built by the
[CryoGARS research group](https://www.cryogars.com/) at Boise State
University. It follows this [digitized pit sheet](docs/reference/digitized_pit_sheet.pdf). It
checks entries as you type, calculates density and SWE live, draws
the snow profile, and archives each pit as SnowEx-style CSVs with its figure
and photographs. It runs on a Mac, Windows or Linux laptop in the field, with
no internet, or as a server for a team.

## Install and run

Download the ZIP for your computer from the
[latest release](https://github.com/cryogars/CryoPit/releases/latest) and unzip
it somewhere permanent and outside iCloud or OneDrive, such as `~/CryoPit` or
`C:\CryoPit`. You need Python 3.11 to 3.14 from any source, such as Homebrew or
your Linux package manager. If you have none,
[python.org](https://www.python.org/downloads/) has installers for macOS and
Windows.

**1. Install** (once, and again after updating or moving CryoPit). Sets up
CryoPit, using the internet this once, and puts **Start CryoPit** and **Back up
CryoPit** in the CryoPit folder. It never touches your data.

- macOS: double-click `install/macOS/Install CryoPit.command`
- Windows: double-click `install\Windows\Install CryoPit.bat`
- Linux: `bash install/Linux/install.sh`

It uses the first Python 3.12 it finds (then 3.13, 3.14, 3.11). To use a
particular Python instead, such as one from pyenv or Conda, set
`CRYOPIT_PYTHON` in `.env` (below) to its full path before installing.

**2. Start CryoPit** (each session). Starts CryoPit and opens it in your
browser; close its window to stop it. Linux: `./start-cryopit.sh`.

**3. Back up CryoPit** (after each session). Saves the database, pits and
photos in one verified ZIP in `CryoPit-data/backups`, or says nothing has
changed since the last one. Copy the newest ZIP off the computer too. CryoPit
never deletes backups: delete old ones yourself once a newer one is safely
copied off. Linux: `./backup-cryopit.sh`.

Your data lives in **CryoPit-data** in your home folder. To keep it elsewhere,
copy `.env.example` to `.env` in the CryoPit folder and set `CRYOPIT_DATA_DIR`
there; other settings, such as the port, go in the same file
([docs/CONFIGURATION.md](docs/CONFIGURATION.md)).

**On a phone or tablet.** CryoPit runs on a computer, and a phone on the same
Wi-Fi can use it in its browser: set `CRYOPIT_HOST=0.0.0.0` in `.env` and
start CryoPit, and its window shows the address to open on the phone. Everyone
on that network can then reach every pit, so do this only on a network you
trust, such as the team's own hotspot.

First run: if macOS "cannot verify" a file, right-click it and choose **Open**;
if Windows "protected your PC", choose **More info**, then **Run anyway**. If
macOS says the installer "could not be executed", run
`chmod +x "install/macOS/Install CryoPit.command"` in Terminal from the
CryoPit folder.

On macOS and Linux, CryoPit will not start on SQLite 3.51.0 or 3.51.1, which
can freeze it, and says how to update (`brew upgrade sqlite` for Homebrew's
Python). Python 3.15 is not supported yet.

## From a terminal

The installer does this for you. By hand, on macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m cryopit              # add --open to open it in the browser too
python -m cryopit.ops backup   # what Back up CryoPit runs
```

In Windows PowerShell, name the version, since a plain `py` picks the newest
Python installed, which CryoPit may not support yet:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m cryopit
```

If PowerShell blocks `Activate.ps1`, run
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first. Keep the
CryoPit folder and its data out of OneDrive (on many Windows computers,
Desktop and Documents are synced): syncing can lock or damage the database.

CryoPit opens at <http://localhost:8502>. To try it on throwaway data, set
`CRYOPIT_DATA_DIR` for that run:

```bash
CRYOPIT_DATA_DIR="$PWD/test-data" python -m cryopit
```

## Combining field laptops

To bring several laptops' pits into one CryoPit, export a transfer file on
each and import it centrally: [docs/MERGING.md](docs/MERGING.md). Never copy
or combine the database files themselves.

## Documentation

**Recording pits:** start with the one-page
**[field guide](docs/FIELD_GUIDE.md)**.

| Using CryoPit | |
|---|---|
| Every check and message | [VALIDATION.md](docs/VALIDATION.md) |
| Density and SWE | [DENSITY.md](docs/DENSITY.md) |
| Liquid water content | [LWC.md](docs/LWC.md) |
| The profile figure | [PLOTS.md](docs/PLOTS.md) |
| Photographs | [PHOTOGRAPHS.md](docs/PHOTOGRAPHS.md) |
| Pit folders and downloads | [STRUCTURE.md](docs/STRUCTURE.md) |

| Looking after it | |
|---|---|
| Backup and restore | [BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) |
| Upgrading | [UPGRADE_ROLLBACK.md](docs/UPGRADE_ROLLBACK.md) |
| Combining field laptops | [MERGING.md](docs/MERGING.md) |
| Settings | [CONFIGURATION.md](docs/CONFIGURATION.md) |

| Running a server | |
|---|---|
| Serving a team | [DEPLOYMENT.md](docs/DEPLOYMENT.md) |
| Security | [SECURITY.md](docs/SECURITY.md) |

## Development

```bash
bash tests/run_all.sh
```

How the interface behaves is set out in
[INTERFACE.md](docs/INTERFACE.md), and what may come next in
[FUTURE_WORK.md](docs/FUTURE_WORK.md). The tests are listed in [tests/README.md](tests/README.md). CI runs them on
Python 3.11 to 3.14, and installs CryoPit as a user would on Windows, macOS and
a clean Ubuntu. Releases follow
[RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md). The database's shape is
[`cryopit/schema.sql`](cryopit/schema.sql), drawn in
[docs/schema.png](docs/schema.png). `requirements.lock` pins every package;
`requirements.txt` holds the ranges to update it from.

## Citation

Citation metadata is in [`CITATION.cff`](CITATION.cff). The outlines of
states, provinces and countries that §1 names a pit's place from are
[Natural Earth](https://www.naturalearthdata.com)'s, in the public domain.
