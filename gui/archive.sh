#!/bin/sh
# Puts PROGRAM and what belongs to it into the release archive ../dist/tarab-gui-VERSION-MACHINE-linux.tar.gz, and
# into another one that says musicctl instead: updates of 0.4.2 and older look for that, and for a program of that name.
# The licences of the crates in the program must come with it, so they are collected into one file.
# Usage: archive.sh PROGRAM
set -eu
program=$(realpath "$1")
cd "$(dirname "$0")"

of_this=gui-$(cargo pkgid | sed 's/.*[#@]//')-$(uname -m)-linux
stages=$(mktemp -d)
stage=$stages/tarab-$of_this
mkdir -p "$stage/assets" ../dist
cp "$program" install.sh README.md ../LICENSE "$stage"
cp -r assets/tarab-gui.desktop assets/tarab-gui.svg assets/icons "$stage/assets"
for crate in "$HOME"/.cargo/registry/src/*/*/; do
    for file in "$crate"LICEN[CS]E* "$crate"COPYING* "$crate"NOTICE*; do
        [ -f "$file" ] && printf '\n===== %s =====\n\n' "${file#"$HOME"/.cargo/registry/src/*/}" && cat "$file"
    done
done > "$stage/THIRD-PARTY-LICENSES.txt" || true
cat assets/fonts/OFL.txt >> "$stage/THIRD-PARTY-LICENSES.txt"
grep -q '===== cpui-' "$stage/THIRD-PARTY-LICENSES.txt"
ln -s tarab-gui "$stage/musicctl-gui"
cp -a "$stage" "$stages/musicctl-$of_this"
for name in "tarab-$of_this" "musicctl-$of_this"; do
    tar -C "$stages" --owner=0 --group=0 -czf "../dist/$name.tar.gz" "$name"
done
rm -r "$stages"
