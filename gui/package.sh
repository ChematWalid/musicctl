#!/bin/sh
# Builds the release archive of the GUI into ../dist. Run it in AlmaLinux 8, so that the program works
# with glibc 2.28 and later (from the repository root; used by .github/workflows/release.yml):
#   docker run --rm -v "$PWD:/src" almalinux:8 /src/gui/package.sh
# The licences of the crates in the program must come with it, so they are collected into one file.
set -eu
cd "$(dirname "$0")"
dnf install -y -q gcc
curl -fsSL https://sh.rustup.rs | sh -s -- -y -q --profile minimal
. "$HOME/.cargo/env"
export CARGO_TARGET_DIR=/tmp/target
cargo build --release --locked
"$CARGO_TARGET_DIR/release/musicctl-gui" --help > /dev/null

name=musicctl-gui-$(cargo pkgid | sed 's/.*[#@]//')-$(uname -m)-linux
stage=/tmp/$name
mkdir -p "$stage/assets" ../dist
cp "$CARGO_TARGET_DIR/release/musicctl-gui" install.sh README.md ../LICENSE "$stage"
cp assets/musicctl-gui.desktop assets/musicctl-gui.svg "$stage/assets"
for crate in "$HOME"/.cargo/registry/src/*/*/; do
    for file in "$crate"LICEN[CS]E* "$crate"COPYING* "$crate"NOTICE*; do
        [ -f "$file" ] && printf '\n===== %s =====\n\n' "${file#"$HOME"/.cargo/registry/src/*/}" && cat "$file"
    done
done > "$stage/THIRD-PARTY-LICENSES.txt" || true
cat assets/fonts/OFL.txt >> "$stage/THIRD-PARTY-LICENSES.txt"
grep -q '===== cpui-' "$stage/THIRD-PARTY-LICENSES.txt"
tar -C /tmp --owner=0 --group=0 -czf "../dist/$name.tar.gz" "$name"
