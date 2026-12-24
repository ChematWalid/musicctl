#!/bin/sh
# Installs musicctl-gui with its menu entry and icon, for the current user only. It also updates one.
# Uses the program beside this script (release archive), or builds it (source checkout).
# With --older it also replaces a newer version.
#
# The new program is put in place as another file: one that is open goes on with its own.
# The first release, 0.1.0, does not know --version.
set -eu
cd "$(dirname "$0")"
data=${XDG_DATA_HOME:-$HOME/.local/share}
installed=$HOME/.local/bin/musicctl-gui

program=./musicctl-gui
if [ ! -f "$program" ]; then
    cargo build --release --locked
    program=${CARGO_TARGET_DIR:-target}/release/musicctl-gui
fi

version_of() {
    "$1" --version 2>/dev/null | sed -n 's/^musicctl\(-gui\)\{0,1\} //p'
}

if ! "$program" --version >/dev/null; then
    echo "This musicctl-gui does not run on this computer. Nothing was changed." >&2
    exit 1
fi
new=$(version_of "$program")
old=
if [ -f "$installed" ]; then
    old=$(version_of "$installed")
    old=${old:-0.1.0}
fi
newest=$(printf '%s\n' "$old" "$new" | sort -V | tail -n 1)
if [ "$newest" != "$new" ] && [ "${1:-}" != --older ]; then
    echo "musicctl-gui $old is installed, and this one is older: $new. Nothing was changed." >&2
    echo "To go back to it: ./install.sh --older" >&2
    exit 1
fi

install -Dm755 "$program" "$installed.new"
mv -f "$installed.new" "$installed"
install -Dm644 assets/musicctl-gui.svg "$data/icons/hicolor/scalable/apps/musicctl-gui.svg"
install -Dm644 assets/musicctl-gui.desktop "$data/applications/musicctl-gui.desktop"
libraries=$(PATH=$PATH:/usr/sbin:/sbin; ldconfig -p 2>/dev/null) || libraries=unknown
case $libraries in
*libxkbcommon-x11.so.0* | unknown) ;;
*)
    echo "Warning: libxkbcommon-x11 is not installed. On X11 musicctl-gui does not start without it; Wayland does not need it." >&2
    echo "Its package is libxkbcommon-x11-0 on Debian and Ubuntu, and libxkbcommon-x11 on Arch and Fedora." >&2
    ;;
esac

musicctl=$(version_of musicctl)
if [ "$musicctl" != "$new" ]; then
    if [ -n "$musicctl" ]; then
        echo "Warning: the musicctl in your PATH is $musicctl, and this GUI is $new. They belong together." >&2
    else
        echo "Warning: musicctl is not in your PATH, or does not run. The GUI needs it." >&2
    fi
    echo "Get it from the same release: uv tool install --force ./musicctl-$new-py3-none-any.whl" >&2
fi

case $old in
"") echo "Installed musicctl-gui $new. $HOME/.local/bin must be in the PATH of your desktop session." ;;
"$new") echo "Installed musicctl-gui $new again." ;;
*) echo "Updated musicctl-gui $old to $new." ;;
esac
if [ -n "$old" ] && pgrep -u "$(id -u)" -x musicctl-gui >/dev/null 2>&1; then
    echo "The GUI that is open is still the version before: close it and open it again."
fi
