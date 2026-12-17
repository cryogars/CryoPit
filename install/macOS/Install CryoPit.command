#!/bin/bash
# Double-click to install CryoPit on this Mac. The first time, macOS may say it
# cannot verify the file: right-click it, choose Open, then Open again.
#
# Safe to run again, to repair the setup or after updating CryoPit. It:
#   1. finds a supported Python (3.11 to 3.14);
#   2. creates CryoPit's own environment (.venv) and installs the pinned
#      packages from requirements.lock (needs internet this once);
#   3. puts "Start CryoPit" and "Back up CryoPit" in the CryoPit folder,
#      written from their templates in cryopit/launchers/.
# It never touches CryoPit's data. CryoPit keeps that in CryoPit-data in your
# home folder (set CRYOPIT_DATA_DIR in .env to keep it elsewhere) and creates
# the folder the first time it starts.

set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$(cd "$HERE/../.." && pwd)"

fail() { echo; echo "INSTALL STOPPED: $*"; [ "${CRYOPIT_NO_PAUSE:-}" ] || read -r -p "Press Return to close."; exit 1; }

echo "Installing CryoPit in $APP"
echo

# 1. A supported Python: 3.12 first (what the Docker image uses), then 3.13,
#    3.14, 3.11. 3.15+ is refused because the pinned packages have no
#    ready-made builds for it yet. A double-clicked script may not see the
#    PATH a terminal has, so the python.org and Homebrew locations are tried.
PY=""
for v in 3.12 3.13 3.14 3.11; do
  for c in "python$v" "/opt/homebrew/bin/python$v" "/usr/local/bin/python$v" \
           "/Library/Frameworks/Python.framework/Versions/$v/bin/python3"; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,14)))' 2>/dev/null; then
      PY="$(command -v "$c")"; break 2
    fi
  done
done
if [ -z "$PY" ] && command -v python3 >/dev/null 2>&1 &&
   python3 -c 'import sys; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,14)))' 2>/dev/null; then
  PY="$(command -v python3)"
fi
if [ -z "$PY" ]; then
  found="$(python3 --version 2>/dev/null || echo none)"
  fail "CryoPit needs Python 3.11 to 3.14 (found: $found).
Install Python 3.12 from https://www.python.org/downloads/ and run this
installer again."
fi
echo "Python: $("$PY" --version) ($PY)"

# 2. CryoPit's own environment and the pinned packages. One built with an
#    unsupported Python, or left half-made without pip by a failed attempt,
#    is rebuilt rather than reused.
venv_ok() {
  "$APP/.venv/bin/python" -c 'import sys; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,14)))' 2>/dev/null &&
    "$APP/.venv/bin/python" -m pip --version >/dev/null 2>&1
}
if [ -e "$APP/.venv" ] && ! venv_ok; then
  echo "Rebuilding CryoPit's environment (.venv)."
  rm -rf "$APP/.venv"
fi
if [ ! -e "$APP/.venv" ]; then
  "$PY" -m venv "$APP/.venv" || fail "could not create $APP/.venv"
fi
echo "Installing packages (this needs internet the first time)..."
"$APP/.venv/bin/python" -m pip install -q --upgrade pip || fail "could not update pip; check the internet connection."
"$APP/.venv/bin/python" -m pip install -q -r "$APP/requirements.lock" || fail "could not install the packages; check the internet connection."
# Loading the app is the final check; it also says where the data will be.
DATA="$(cd "$APP" && "$APP/.venv/bin/python" -c "import cryopit.web; from cryopit.config import DATA_DIR; print(DATA_DIR)")" ||
  fail "CryoPit does not load; see the messages above."

# 3. Start and Back up, each written from cryopit/launchers/<its name>.template.
#    They run CryoPit from the folder they sit in, so nothing is filled in.
#    Written as new files, not copied: a copy would carry the download's
#    quarantine mark, and macOS would then warn about Start as well.
for name in "Start CryoPit.command" "Back up CryoPit.command"; do
  cat "$APP/cryopit/launchers/$name.template" > "$APP/$name" && chmod +x "$APP/$name" ||
    fail "could not write $APP/$name"
done

echo
echo "CryoPit is installed. In the CryoPit folder:"
echo "  Start CryoPit      starts CryoPit and opens it in your browser"
echo "  Back up CryoPit    saves all of CryoPit's data to one verified ZIP"
echo "Your data is kept in $DATA"
[ -z "${CRYOPIT_NO_PAUSE:-}" ] && open "$APP" 2>/dev/null
[ "${CRYOPIT_NO_PAUSE:-}" ] || read -r -p "Press Return to close."
exit 0
