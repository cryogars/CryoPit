#!/bin/bash
# Double-click to install CryoPit on this Mac. The first time, macOS may say it
# cannot verify the file: right-click it, choose Open, then Open again.
#
# Safe to run again, to repair the setup or after updating CryoPit. It:
#   1. finds a supported Python (3.11 to 3.14);
#   2. creates CryoPit's own environment (.venv) and installs the pinned
#      packages from requirements.lock (needs internet this once);
#   3. creates the data folder ~/CryoPit-data (or $CRYOPIT_DATA_HOME);
#   4. writes "Start CryoPit" and "Back up CryoPit" into that folder, from the
#      .template files next to this one.
# It never touches an existing database, export folder or backup.

set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$(cd "$HERE/../.." && pwd)"
DATA="${CRYOPIT_DATA_HOME:-$HOME/CryoPit-data}"

fail() { echo; echo "INSTALL STOPPED: $*"; [ "${CRYOPIT_NO_PAUSE:-}" ] || read -r -p "Press Return to close."; exit 1; }

echo "Installing CryoPit"
echo "  app:  $APP"
echo "  data: $DATA"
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
(cd "$APP" && "$APP/.venv/bin/python" -c "import cryopit.web") || fail "CryoPit does not load; see the messages above."

# 3 and 4. Data folder and launchers. The launchers are rewritten every time
# (they hold the app's location); data is never touched. Each launcher is
# written from "<its name>.template" in this folder.
mkdir -p "$DATA/exports" "$DATA/backups" || fail "could not create $DATA"
START="$DATA/Start CryoPit.command"
BACKUP="$DATA/Back up CryoPit.command"
app_sed="$(printf '%s' "$APP" | sed 's/[\\|&]/\\&/g')"   # the path may hold & or |
for out in "$START" "$BACKUP"; do
  sed "s|__APP__|$app_sed|g" "$HERE/$(basename "$out").template" > "$out" && chmod +x "$out" ||
    fail "could not write $out"
done

echo
echo "CryoPit is installed."
echo "  Start it:   $START"
echo "  Back it up: $BACKUP"
[ -z "${CRYOPIT_NO_PAUSE:-}" ] && open "$DATA" 2>/dev/null
[ "${CRYOPIT_NO_PAUSE:-}" ] || read -r -p "Press Return to close."
exit 0
