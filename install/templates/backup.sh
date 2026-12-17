#!/bin/bash
# Back up CryoPit: the database and every archived pit folder and photo, in one
# verified ZIP in the backups/ folder next to this file. Safe while CryoPit is
# open: saving pauses for the few seconds the copy takes.
#
# Run it after each field-day entry session. Copy the newest ZIP off this
# computer too (external drive or institutional storage): a backup on the same
# disk does not survive losing the computer.

APP="__APP__"
DATA="$(cd "$(dirname "$0")" && pwd)"
OUT="$DATA/backups/cryopit-$(date +%F-%H%M%S).zip"

export CRYOPIT_DB_PATH="$DATA/cryopit.db"
export CRYOPIT_EXPORT_DIR="$DATA/exports"

cd "$APP" || { echo "CryoPit app folder not found: $APP"; read -r -p "Press Return to close."; exit 1; }

if [ ! -f "$CRYOPIT_DB_PATH" ]; then
  echo "No CryoPit database yet at $CRYOPIT_DB_PATH; nothing to back up."
  read -r -p "Press Return to close."
  exit 1
fi

echo "Backing up to $OUT"
if "$APP/.venv/bin/python" -m cryopit.ops backup --output "$OUT" &&
   "$APP/.venv/bin/python" -m cryopit.ops verify "$OUT"; then
  echo
  echo "Backup created and verified: $OUT"
else
  echo
  echo "BACKUP FAILED. Do not rely on it; keep the messages above."
fi
read -r -p "Press Return to close."
