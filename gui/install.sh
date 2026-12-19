#!/bin/sh
# Builds musicctl-gui and installs it with its menu entry and icon, for the current user only.
set -eu
cd "$(dirname "$0")"
target=${CARGO_TARGET_DIR:-target}
data=${XDG_DATA_HOME:-$HOME/.local/share}

cargo build --release --locked
install -Dm755 "$target/release/musicctl-gui" "$HOME/.local/bin/musicctl-gui"
install -Dm644 assets/musicctl-gui.svg "$data/icons/hicolor/scalable/apps/musicctl-gui.svg"
install -Dm644 assets/musicctl-gui.desktop "$data/applications/musicctl-gui.desktop"
echo "Installed musicctl-gui. $HOME/.local/bin must be in the PATH of your desktop session."
