#!/bin/sh
# Puts PROGRAM and what belongs to it into the release archive ../dist/musicctl-gui-VERSION-MACHINE-linux.tar.gz.
# The licences of the crates in the program must come with it, so they are collected into one file.
# Usage: archive.sh PROGRAM
set -eu
program=$(realpath "$1")
cd "$(dirname "$0")"

name=musicctl-gui-$(cargo pkgid | sed 's/.*[#@]//')-$(uname -m)-linux
stages=$(mktemp -d)
stage=$stages/$name
mkdir -p "$stage/assets" ../dist
cp "$program" install.sh README.md ../LICENSE "$stage"
cp assets/musicctl-gui.desktop assets/musicctl-gui.svg "$stage/assets"
for crate in "$HOME"/.cargo/registry/src/*/*/; do
    for file in "$crate"LICEN[CS]E* "$crate"COPYING* "$crate"NOTICE*; do
        [ -f "$file" ] && printf '\n===== %s =====\n\n' "${file#"$HOME"/.cargo/registry/src/*/}" && cat "$file"
    done
done > "$stage/THIRD-PARTY-LICENSES.txt" || true
cat assets/fonts/OFL.txt >> "$stage/THIRD-PARTY-LICENSES.txt"
grep -q '===== cpui-' "$stage/THIRD-PARTY-LICENSES.txt"
tar -C "$stages" --owner=0 --group=0 -czf "../dist/$name.tar.gz" "$name"
rm -r "$stages"
