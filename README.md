# ❄ CryoPit

CryoPit is a browser-based snow-pit data logger developed by the [CryoGARS research group](https://www.cryogars.com/) at Boise State University. A Python/Flask backend stores observations in SQLite and produces archive products, while the browser interface supports structured field entry, live derived values, profile visualization, coordinate conversion, photographs, and offline-first field workflows.

CryoPit can run on a single Mac, Linux, or Windows laptop in the field, or as a shared institutional service.

## What CryoPit does

- Guides entry of pit identity, weather, ground conditions, temperature, density, LWC, stratigraphy, SSA, instruments, and field tasks using the [digitized pit sheet](docs/reference/digitized_pit_sheet.pdf) as the workflow reference.
- Converts between WGS84 latitude/longitude and UTM coordinates in the browser.
- Calculates bulk density and SWE live from measured density intervals and documented gap-filling rules.
- Generates snow-profile figures from temperature, density, and stratigraphy observations.
- Stores archived pits in a normalized SQLite database with stable internal pit identifiers.
- Creates SnowEx-style CSV products and a dedicated archive folder for each pit.
- Keeps photographs and other attachments associated with the pit, including stratigraphy depth intervals where applicable.
- Supports verified one-way transfer of field-laptop records into a central CryoPit installation without copying SQLite rows directly.

## Install and run

You need Python 3.11 to 3.14 from any source, such as Homebrew or your Linux
package manager. If you have none, [python.org](https://www.python.org/downloads/)
has installers for macOS and Windows. Unzip CryoPit somewhere permanent and
outside iCloud or OneDrive, such as `~/CryoPit` or `C:\CryoPit`.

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

## Requirements

- Python 3.11 to 3.14 (3.12 recommended: it is what the Docker image uses).
  Python 3.15 is not supported yet: the pinned packages have no ready-made
  builds for it, and on Windows the install fails.
- On macOS and Linux, a Python whose SQLite is not 3.51.0 or 3.51.1. Those two
  can freeze the server, so CryoPit refuses to start on them and says how to
  update (`brew upgrade sqlite` for Homebrew's Python). Python's SQLite comes
  with the Python: python.org's carries its own, Homebrew's uses Homebrew's
  `sqlite`, and Linux uses the system's. Windows is not affected.
- A modern browser

CryoPit provides two dependency files for different purposes:

- [`requirements.lock`](requirements.lock): fully pinned environment for normal `venv` and production installs.
- [`requirements.txt`](requirements.txt): maintainer-facing direct dependency policy used when intentionally updating dependency ranges.

## Manual install

The installer above does this for you. To set up by hand instead:

macOS or Linux:

```bash
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.lock
```

Windows PowerShell (install Python 3.12 from python.org first if `py -0`
does not list it; any of 3.11 to 3.14 also works, so change `-3.12` to match):

```powershell
py -0
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python --version
python -m pip install --upgrade pip
python -m pip install -r requirements.lock
```

Name the version (`-3.12`): a plain `py` picks the newest Python installed,
which may be one CryoPit does not support yet. Keep the CryoPit folder and its
data outside OneDrive (on many Windows machines Desktop and Documents are
synced): syncing can lock or damage the database while CryoPit is using it.

If PowerShell blocks activation for the current terminal:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## Run CryoPit locally

For a simple local run:

```bash
python -m cryopit              # add --open to open it in the browser too
python -m cryopit.ops backup   # what Back up CryoPit runs
```

Then open <http://localhost:8502>. However it is started, CryoPit keeps its
data in `CryoPit-data` in your home folder unless `CRYOPIT_DATA_DIR` says
otherwise, in the environment or in the CryoPit folder's `.env` (the
environment wins). For example, to try CryoPit on throwaway data:

```bash
CRYOPIT_DATA_DIR="$PWD/test-data" python -m cryopit
```

or in Windows PowerShell:

```powershell
$env:CRYOPIT_DATA_DIR = "$PWD\test-data"; python -m cryopit
```

For the complete configuration reference, including ports, campaign naming, attachment limits, rendering limits, authentication, and server settings, see **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)**.

## Shared and institutional deployment

CryoPit can be exposed on a LAN or deployed behind an institutional authentication proxy. Shared deployments require deliberate storage, authentication, backup, and concurrency configuration rather than simply exposing a local development instance.

See:

- **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** for Docker, LAN, institutional, and hosted deployment.
- **[docs/SECURITY.md](docs/SECURITY.md)** for the authentication and authorization boundary.
- **[docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md)** for consistent backups and restore drills.

## Data, calculations, and archive products

CryoPit keeps the scientific rules and storage behavior documented separately so the README does not duplicate implementation details:

- **Density and SWE:** [docs/DENSITY.md](docs/DENSITY.md)
- **Liquid water content:** [docs/LWC.md](docs/LWC.md)
- **Profile figure conventions:** [docs/PLOTS.md](docs/PLOTS.md)
- **Photographs and attachments:** [docs/PHOTOGRAPHS.md](docs/PHOTOGRAPHS.md)
- **Archive folders and downloads:** [docs/STRUCTURE.md](docs/STRUCTURE.md)
- **Validation rules:** [docs/VALIDATION.md](docs/VALIDATION.md)

The canonical SQLite schema is [`cryopit/schema.sql`](cryopit/schema.sql). A rendered schema diagram is available at [docs/schema.png](docs/schema.png).

## Field-laptop transfer

Independent field laptops should **not** be combined by copying or merging SQLite rows. CryoPit provides a verified transfer-bundle workflow that preserves stable pit identity, revision ancestry, attachments, archive content, and provenance while rebuilding normalized rows in the destination database.

See **[docs/MERGING.md](docs/MERGING.md)** for export, inspection, dry-run, import, idempotency, and conflict handling.

## Documentation

| Topic | Reference |
| --- | --- |
| Configuration | [docs/CONFIGURATION.md](docs/CONFIGURATION.md) |
| Deployment | [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) |
| Security model | [docs/SECURITY.md](docs/SECURITY.md) |
| Backup and restore | [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) |
| Upgrade and rollback | [docs/UPGRADE_ROLLBACK.md](docs/UPGRADE_ROLLBACK.md) |
| Field transfer | [docs/MERGING.md](docs/MERGING.md) |
| Density and SWE | [docs/DENSITY.md](docs/DENSITY.md) |
| Liquid water content | [docs/LWC.md](docs/LWC.md) |
| Profile figures | [docs/PLOTS.md](docs/PLOTS.md) |
| Photographs | [docs/PHOTOGRAPHS.md](docs/PHOTOGRAPHS.md) |
| Archive structure | [docs/STRUCTURE.md](docs/STRUCTURE.md) |
| Validation | [docs/VALIDATION.md](docs/VALIDATION.md) |
| Interface and accessibility | [docs/INTERFACE.md](docs/INTERFACE.md) |
| Release checks | [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md) |
| Future work | [docs/FUTURE_WORK.md](docs/FUTURE_WORK.md) |
| Test suite | [tests/README.md](tests/README.md) |
| Changes | [CHANGELOG.md](CHANGELOG.md) |

## Development and testing

Run the repository test suite with:

```bash
bash tests/run_all.sh
```

The test inventory and environment-specific notes are documented in **[tests/README.md](tests/README.md)**. CI also checks the locked Python environment on Python 3.11 to 3.14, and installs and runs CryoPit on Windows and macOS.

## Citation

Software citation metadata is provided in [`CITATION.cff`](CITATION.cff).

The outlines of states, provinces and countries that §1 names a pit's place from are [Natural Earth](https://www.naturalearthdata.com)'s, in the public domain.
