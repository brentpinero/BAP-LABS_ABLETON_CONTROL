#!/bin/sh
# Copies the repo's Remote Script into Live's own folder (Live runs that copy, not the repo's),
# keeping a dated backup of what was there. Quit Live first, then start it again afterwards:
# Live only reads the script when it starts.
#
#   sh harness/install_remote_script.sh
set -e
SRC="$(cd "$(dirname "$0")" && pwd)/AbletonMCP_Extended"
DST="/Applications/Ableton Live 12 Suite.app/Contents/App-Resources/MIDI Remote Scripts/AbletonMCP"
if pgrep -f "Ableton Live 12" >/dev/null; then
    echo "Live is running. Quit it first, then run this again."
    exit 1
fi
[ -d "$DST" ] || { echo "Not found: $DST"; exit 1; }
STAMP="$(date +%Y%m%d-%H%M%S)"
cp "$DST/__init__.py" "$DST/__init__.py.bak-mirror-$STAMP"
cp "$SRC/__init__.py" "$SRC/mirror_commands.py" "$DST/"
rm -rf "$DST/__pycache__"
echo "Installed. Backup: __init__.py.bak-mirror-$STAMP. Start Live to load it."
