#!/bin/sh
# Installs musicctl-gui with its menu entry and icon, for the current user only.
# Uses the program beside this script (release archive), or builds it (source checkout).
set -eu
cd "$(dirname "$0")"
data=${XDG_DATA_HOME:-$HOME/.local/share}

program=musicctl-gui
if [ ! -f "$program" ]; then
    cargo build --release --locked
    program=${CARGO_TARGET_DIR:-target}/release/musicctl-gui
fi
install -Dm755 "$program" "$HOME/.local/bin/musicctl-gui"
install -Dm644 assets/musicctl-gui.svg "$data/icons/hicolor/scalable/apps/musicctl-gui.svg"
install -Dm644 assets/musicctl-gui.desktop "$data/applications/musicctl-gui.desktop"
echo "Installed musicctl-gui. $HOME/.local/bin must be in the PATH of your desktop session."
