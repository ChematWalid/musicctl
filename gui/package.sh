#!/bin/sh
# Builds the release archive of the GUI into ../dist. Run it in AlmaLinux 8, so that the program works
# with glibc 2.28 and later: .github/workflows/release.yml has the command, for the repository root.
# rustup is of one version, whose checksum is that of https://static.rust-lang.org/rustup/archive/VERSION/. It checks
# what it downloads.
set -eu
cd "$(dirname "$0")"
dnf install -y -q gcc
rustup=https://static.rust-lang.org/rustup/archive/1.29.4/x86_64-unknown-linux-gnu/rustup-init
curl -fsSL "$rustup" -o /tmp/rustup-init
echo "dd881cd289f588cae10e098b675fe77e2dc66cba7246a2ef2381f33a0f363c13  /tmp/rustup-init" | sha256sum --check
chmod +x /tmp/rustup-init
/tmp/rustup-init -y -q --profile minimal
. "$HOME/.cargo/env"
export CARGO_TARGET_DIR=/tmp/target
cargo build --release --locked
"$CARGO_TARGET_DIR/release/musicctl-gui" --help > /dev/null

exec ./archive.sh "$CARGO_TARGET_DIR/release/musicctl-gui"
