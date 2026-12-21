#!/bin/bash
# End-to-end check of the Linux installer and launchers in a clean Ubuntu
# container (no Python, no curl), as an ordinary user. Needs Docker and
# internet; not part of run_all.sh, but CI runs it. Run from anywhere:
#     bash tests/linux_installer_docker.sh
#
# It walks the path a new Linux user takes: no Python (clear stop), Python
# without python3-venv (stop naming the package), the rerun after installing
# it, then Start (twice: the second finds it running) and Back up. The data
# folder is CryoPit's default, ~/CryoPit-data; nothing configures it. Last,
# CRYOPIT_PYTHON in .env: a wrong one stops the install, a right one is used.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [ "${1:-}" != "--inside" ]; then
  exec docker run --rm -v "$ROOT:/src:ro" ubuntu:24.04 bash /src/tests/linux_installer_docker.sh --inside
fi

# ---- inside the container, as root ----
export DEBIAN_FRONTEND=noninteractive
fail() { echo "FAIL: $*"; exit 1; }
useradd -m field
mkdir /home/field/CryoPit
tar -C /src --exclude=./.venv --exclude=./node_modules --exclude=./tests/node_modules --exclude=./.git -cf - . |
  tar -C /home/field/CryoPit -xf -
chown -R field:field /home/field/CryoPit
# BROWSER: Python's webbrowser runs this instead of a browser, so the test
# sees exactly which address Start asked to open.
printf '#!/bin/sh\necho "$1" >> /tmp/opened.txt\n' > /usr/local/bin/record-browser
chmod +x /usr/local/bin/record-browser
as_field() { runuser -u field -- env CRYOPIT_NO_PAUSE=1 HOME=/home/field BROWSER=record-browser bash -c "cd ~ && $1"; }
# Output is captured before it is searched: "cmd | grep -q" under pipefail
# fails at random when grep exits while cmd is still writing.
run() { as_field "$1" 2>&1 || true; }
expect() { grep -qF "$2" <<<"$1" || { echo "$1"; fail "$3"; }; }
APP=/home/field/CryoPit
DATA=/home/field/CryoPit-data
! command -v curl >/dev/null || fail "image unexpectedly has curl"

echo "1. no Python"
expect "$(run "bash CryoPit/install/Linux/install.sh")" "CryoPit needs Python 3.11 to 3.14 (found: none)" "no clear stop without Python"

apt-get update -qq >/dev/null && apt-get install -y -qq python3 >/dev/null 2>&1
echo "2. python3 without python3-venv"
expect "$(run "bash CryoPit/install/Linux/install.sh")" "sudo apt install python3-venv" "no python3-venv hint"

apt-get install -y -qq python3-venv >/dev/null 2>&1
echo "3. rerun after installing python3-venv"
out="$(run "bash CryoPit/install/Linux/install.sh")"
expect "$out" "CryoPit is installed." "rerun did not install"
expect "$out" "Python: 3.12" "installer did not show the Python it uses"
expect "$out" "Your data is kept in $DATA" "installer did not name the data folder"
[ -x "$APP/start-cryopit.sh" ] && [ -x "$APP/backup-cryopit.sh" ] || fail "Start/Back up missing"
expect "$(run "$APP/backup-cryopit.sh </dev/null")" "nothing to back up" "Back up before any data"

echo "4. start-cryopit.sh"
as_field "$APP/start-cryopit.sh </dev/null > /tmp/start.log 2>&1 &"
health() { python3 -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8502/healthz', timeout=1).read().decode())" 2>/dev/null; }
for _ in $(seq 1 60); do health && break; sleep 0.5; done
expect "$(health || cat /tmp/start.log)" '"ok":true' "CryoPit did not start"
expect "$(run "$APP/start-cryopit.sh </dev/null")" "already running" "second Start did not find it running"
expect "$(cat /tmp/opened.txt)" "http://localhost:8502
http://localhost:8502" "Start did not open CryoPit's address each time"
[ -f "$DATA/cryopit.db" ] || fail "no database in $DATA"
pkill -f "python -m cryopit"; sleep 1

echo "5. backup-cryopit.sh"
expect "$(run "$APP/backup-cryopit.sh </dev/null")" "Backup created and verified: $DATA/backups/cryopit-" "backup failed"
ls "$DATA/backups"/cryopit-*.zip >/dev/null || fail "no backup ZIP"

echo "6. CRYOPIT_PYTHON in .env"
printf 'CRYOPIT_PYTHON = /usr/bin/python3.99   # a typo\n' > "$APP/.env"
out="$(run "bash CryoPit/install/Linux/install.sh")"
expect "$out" "INSTALL STOPPED: CRYOPIT_PYTHON (set in $APP/.env) is /usr/bin/python3.99, which cannot be run." "a wrong CRYOPIT_PYTHON did not stop the install"
printf 'CRYOPIT_PYTHON="/usr/bin/python3.12"\n' > "$APP/.env"
out="$(run "bash CryoPit/install/Linux/install.sh")"
expect "$out" "at /usr/bin/python3.12" "CRYOPIT_PYTHON was not used"
expect "$out" "CryoPit is installed." "install with CRYOPIT_PYTHON failed"
! grep -q "Rebuilding" <<<"$out" || fail "an environment already built from that Python was rebuilt"

echo "Linux installer end-to-end: all steps passed"
