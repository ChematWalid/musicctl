#!/bin/sh
# Installs tarab-gui with its menu entry and icon, for the current user only. It also updates one.
# Uses the program beside this script (release archive), or builds it (source checkout).
# With --older it also replaces a newer version.
#
# The new program is put in place as another file: one that is open goes on with its own.
# The first release, 0.1.0, does not know --version.
# The GUI was called musicctl-gui once: that name goes on as a link where it is installed, and leaves the menu.
set -eu
cd "$(dirname "$0")"
data=${XDG_DATA_HOME:-$HOME/.local/share}
installed=$HOME/.local/bin/tarab-gui
former=$HOME/.local/bin/musicctl-gui

program=./tarab-gui
if [ ! -f "$program" ]; then
    cargo build --release --locked
    program=${CARGO_TARGET_DIR:-target}/release/tarab-gui
fi

version_of() {
    "$1" --version 2>/dev/null | sed -nE 's/^(tarab|musicctl)(-gui)? //p'
}

if ! "$program" --version >/dev/null; then
    echo "This tarab-gui does not run on this computer. Nothing was changed." >&2
    exit 1
fi
new=$(version_of "$program")
old=
for before in "$installed" "$former"; do
    if [ -z "$old" ] && [ -f "$before" ]; then
        old=$(version_of "$before")
        old=${old:-0.1.0}
    fi
done
newest=$(printf '%s\n' "$old" "$new" | sort -V | tail -n 1)
if [ "$newest" != "$new" ] && [ "${1:-}" != --older ]; then
    echo "tarab-gui $old is installed, and this one is older: $new. Nothing was changed." >&2
    echo "To go back to it: ./install.sh --older" >&2
    exit 1
fi

install -Dm755 "$program" "$installed.new"
mv -f "$installed.new" "$installed"
if [ -f "$former" ]; then
    ln -sf tarab-gui "$former.new"
    mv -f "$former.new" "$former"
fi
install -Dm644 assets/tarab-gui.svg "$data/icons/hicolor/scalable/apps/tarab-gui.svg"
for icon in assets/icons/*.png; do
    side=$(basename "$icon" .png)
    install -Dm644 "$icon" "$data/icons/hicolor/${side}x$side/apps/tarab-gui.png"
done
install -Dm644 assets/tarab-gui.desktop "$data/applications/tarab-gui.desktop"
rm -f "$data/icons/hicolor/scalable/apps/musicctl-gui.svg" "$data/applications/musicctl-gui.desktop"
libraries=$(PATH=$PATH:/usr/sbin:/sbin; ldconfig -p 2>/dev/null) || libraries=unknown
case $libraries in
*libxkbcommon-x11.so.0* | unknown) ;;
*)
    echo "Warning: libxkbcommon-x11 is not installed. On X11 tarab-gui does not start without it; Wayland does not need it." >&2
    echo "Its package is libxkbcommon-x11-0 on Debian and Ubuntu, and libxkbcommon-x11 on Arch and Fedora." >&2
    ;;
esac

tarab=$(version_of tarab)
if [ "$tarab" != "$new" ]; then
    if [ -n "$tarab" ]; then
        echo "Warning: the tarab in your PATH is $tarab, and this GUI is $new. They belong together." >&2
    else
        echo "Warning: tarab is not in your PATH, or does not run. The GUI needs it." >&2
    fi
    echo "Get it from the same release: uv tool install --force ./musicctl-$new-py3-none-any.whl" >&2
fi

case $old in
"") echo "Installed tarab-gui $new. $HOME/.local/bin must be in the PATH of your desktop session." ;;
"$new") echo "Installed tarab-gui $new again." ;;
*) echo "Updated tarab-gui $old to $new." ;;
esac
if [ -n "$old" ] && pgrep -u "$(id -u)" -x "tarab-gui|musicctl-gui" >/dev/null 2>&1; then
    echo "The GUI that is open is still the version before: close it and open it again."
fi
