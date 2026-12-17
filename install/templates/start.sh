#!/bin/bash
# Start CryoPit. Double-click this file (Mac) or run it (Linux); it opens
# CryoPit in your browser. To stop CryoPit, close this terminal window (or
# press Control-C).
#
# The data lives in this folder (cryopit.db and exports/). The paths are set
# here, not in a .env file in the app folder, so running the app's test suite
# can never touch real field data. Keep this folder out of synced folders
# (iCloud Desktop/Documents, Dropbox, OneDrive): syncing a live database can
# lock or damage it.

APP="__APP__"
DATA="$(cd "$(dirname "$0")" && pwd)"
URL="http://localhost:${CRYOPIT_PORT:-8502}"

export CRYOPIT_DB_PATH="$DATA/cryopit.db"
export CRYOPIT_EXPORT_DIR="$DATA/exports"

# "Is CryoPit up?" with its own Python, so no curl is needed (minimal Linux).
up() { "$APP/.venv/bin/python" -c "import sys,urllib.request; urllib.request.urlopen(sys.argv[1], timeout=1)" "$URL/healthz" >/dev/null 2>&1; }

# Already running? Just open it.
if up; then
  echo "CryoPit is already running. Opening $URL"
  [ "$(uname -s)" = Darwin ] && open "$URL" || xdg-open "$URL" >/dev/null 2>&1
  exit 0
fi

cd "$APP" || { echo "CryoPit app folder not found: $APP"; read -r -p "Press Return to close."; exit 1; }

echo "Starting CryoPit"
echo "  data:    $DATA"
echo "  address: $URL"
echo "Close this window to stop CryoPit."
echo

# Open the browser once the server answers.
( for _ in $(seq 1 60); do
    up && { if [ "$(uname -s)" = Darwin ]; then open "$URL"; else xdg-open "$URL" >/dev/null 2>&1; fi; exit 0; }
    sleep 0.5
  done ) &

"$APP/.venv/bin/python" -m cryopit
status=$?
echo
echo "CryoPit stopped (exit $status)."
read -r -p "Press Return to close."
