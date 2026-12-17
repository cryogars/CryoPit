#!/bin/bash
# Double-click to install CryoPit on this Mac. The first time, macOS may say it
# cannot verify the file: right-click it, choose Open, then Open again.
exec bash "$(cd "$(dirname "$0")/.." && pwd)/install.sh"
