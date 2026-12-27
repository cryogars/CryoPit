#!/bin/bash
# Double-click to install CryoPit on this Mac. The first time, macOS may say it
# cannot verify the file: right-click it and choose Open, or press Open Anyway in
# System Settings, Privacy & Security.
#
# Safe to run again, to repair the setup or after updating CryoPit. It:
#   1. finds a supported Python (3.11 to 3.14), or uses CRYOPIT_PYTHON;
#   2. creates CryoPit's own environment (.venv) and installs the pinned
#      packages from requirements.lock (needs internet this once);
#   3. puts "Start CryoPit" in the CryoPit folder,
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
# Python refuses such a path. Finder shows a colon in a folder's name as a slash.
case "$APP" in *:*) fail "a folder that CryoPit is in has a / in its name, which Python does not allow.
Rename that folder and run this installer again." ;; esac

# 1. The Python to build CryoPit's environment from. CRYOPIT_PYTHON, when set
#    (in the environment, else in this CryoPit folder's .env), names it: a full
#    path or a command such as python3.12. It is used as given or the install
#    stops; there is no fallback to searching. Otherwise the search below.
supported() { "$1" -c 'import sys; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,14)))' 2>/dev/null; }
# A setting's value in a .env file as CryoPit reads it: the last line that sets
# it, without surrounding quotes or a trailing " # comment".
env_value() {
  sed -n "s/^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}$1[[:space:]]*=[[:space:]]*//p" "$2" | tail -n 1 | tr -d '\r' |
    sed -e "s/^\"\(.*\)\"[[:space:]]*\(#.*\)\{0,1\}\$/\1/" -e t -e "s/^'\(.*\)'[[:space:]]*\(#.*\)\{0,1\}\$/\1/" -e t \
        -e 's/[[:space:]]\{1,\}#.*$//' -e 's/[[:space:]]*$//'
}
WANT="${CRYOPIT_PYTHON:-}"; FROM="set in the environment"
if [ -z "$WANT" ] && [ -f "$APP/.env" ]; then
  WANT="$(env_value CRYOPIT_PYTHON "$APP/.env")"; FROM="set in $APP/.env"
fi
PY=""
if [ -n "$WANT" ]; then
  case "$WANT" in "~/"*) WANT="$HOME/${WANT#"~/"}" ;; esac
  PY="$(command -v "$WANT" 2>/dev/null)"
  version="$([ -n "$PY" ] && "$PY" -c 'import sys; print(sys.version.split()[0])' 2>/dev/null)"
  [ -n "$version" ] || fail "CRYOPIT_PYTHON ($FROM) is $WANT, which cannot be run.
Correct or remove that setting and run this installer again."
  supported "$PY" || fail "CRYOPIT_PYTHON ($FROM) is Python $version; CryoPit needs 3.11 to 3.14.
Correct or remove that setting and run this installer again."
else
  # Search: 3.12 first (what the Docker image uses), then 3.13, 3.14, 3.11;
  # 3.15+ is refused because the pinned packages have no ready-made builds
  # for it yet. A double-clicked script may not see the PATH a terminal has,
  # so the python.org and Homebrew locations are tried too.
  for v in 3.12 3.13 3.14 3.11; do
    for c in "python$v" "/opt/homebrew/bin/python$v" "/usr/local/bin/python$v" \
             "/Library/Frameworks/Python.framework/Versions/$v/bin/python3"; do
      if command -v "$c" >/dev/null 2>&1 && supported "$c"; then
        PY="$(command -v "$c")"; break 2
      fi
    done
  done
  if [ -z "$PY" ] && command -v python3 >/dev/null 2>&1 && supported python3; then
    PY="$(command -v python3)"
  fi
  if [ -z "$PY" ]; then
    found="$(python3 --version 2>/dev/null || echo none)"
    fail "CryoPit needs Python 3.11 to 3.14 (found: $found).
Install Python 3.12 from https://www.python.org/downloads/ and run this
installer again, or name one with CRYOPIT_PYTHON in .env."
  fi
fi
echo "Python: $("$PY" -c 'import sys; print(sys.version.split()[0], "at", sys.executable)')"

# 2. CryoPit's own environment and the pinned packages. One built with an
#    unsupported Python, or left half-made without pip by a failed attempt,
#    is rebuilt rather than reused; so, when CRYOPIT_PYTHON is set, is one
#    built from any other Python, so changing that setting takes effect.
#    SAME_PY asks Python itself, so links and pyenv shims resolve to the real
#    interpreter. (The Windows installer runs the identical line.)
SAME_PY="import os,sys,subprocess;r=subprocess.run([sys.argv[1],'-c','import os,sys;print(os.path.realpath(sys._base_executable))'],capture_output=True,text=True);sys.exit(0 if r.returncode==0 and os.path.normcase(r.stdout.strip())==os.path.normcase(os.path.realpath(sys.executable)) else 1)"
venv_ok() {
  supported "$APP/.venv/bin/python" && "$APP/.venv/bin/python" -m pip --version >/dev/null 2>&1 &&
    { [ -z "$WANT" ] || "$PY" -c "$SAME_PY" "$APP/.venv/bin/python" 2>/dev/null; }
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
# The figure is loaded too: the first time, Matplotlib lists the computer's
# fonts, 20 s on some Macs, and the first pit would have to wait for that.
DATA="$(cd "$APP" && "$APP/.venv/bin/python" -c "import cryopit.web, cryopit.plot; from cryopit.config import DATA_DIR; print(DATA_DIR)")" ||
  fail "CryoPit does not load; see the messages above."

# 3. Start, written from cryopit/launchers/<its name>.template. It runs CryoPit
#    from the folder it sits in, so nothing is filled in. Written as a new
#    file, not copied: a copy would carry the download's quarantine mark, and
#    macOS would then warn about Start as well.
name="Start CryoPit.command"
cat "$APP/cryopit/launchers/$name.template" > "$APP/$name" && chmod +x "$APP/$name" ||
  fail "could not write $APP/$name"

echo
echo "CryoPit is installed. Start CryoPit, in the CryoPit folder, opens it in your browser."
echo "Your data is kept in $DATA"
[ -z "${CRYOPIT_NO_PAUSE:-}" ] && open "$APP" 2>/dev/null
[ "${CRYOPIT_NO_PAUSE:-}" ] || read -r -p "Press Return to close."
exit 0
