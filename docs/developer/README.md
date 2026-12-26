# Developer notes

- [HOW_IT_WORKS.md](HOW_IT_WORKS.md): how pits and photographs are stored
- [INTERFACE.md](INTERFACE.md): what to keep true when changing the page
- [FUTURE_WORK.md](FUTURE_WORK.md): what may come next
- [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md): before a release
- [tests/README.md](../../tests/README.md): what each test covers
- [`cryopit/schema.sql`](../../cryopit/schema.sql): the database, drawn in
  [schema.png](../schema.png)

## Run from a terminal

The installer does this for you. By hand, on macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m cryopit              # add --open to open the browser too
```

In Windows PowerShell, name the Python version, since a plain `py` picks the
newest one installed:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m cryopit
```

If PowerShell blocks `Activate.ps1`, first run
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`.

CryoPit opens at <http://localhost:8502>. To try it on throwaway data:

```bash
CRYOPIT_DATA_DIR="$PWD/test-data" python -m cryopit
```

## Test

```bash
npm ci --prefix tests
bash tests/run_all.sh
```

CI runs the same on Python 3.11 and 3.12, and the main suites on 3.13 and 3.14. It also
installs CryoPit as a user would on Windows, macOS and a clean Ubuntu.
`requirements.lock` pins every package; `requirements.txt` holds the ranges to update
it from.

`python tools/build_places.py` rebuilds the outlines that Identity names a place from.
`python tools/build_icons.py` redraws the app icons from the logo.
