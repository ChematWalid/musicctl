# musicctl-gui

A native desktop window for musicctl, for Linux. `musicctl` does all the work: the GUI calls it
with `--json` and shows the answers.

## Install a release

Download `musicctl-gui-*-linux.tar.gz` from the [releases](https://github.com/ChematWalid/musicctl/releases)
(x86-64, glibc 2.28 or later), unpack it and run `./install.sh` inside. It needs no Rust. Install
`musicctl` itself too (see the main README).

## Build and run

You need Rust 1.89 or later (`rustup`), and a working `musicctl` (see the main README).

```sh
cd gui
cargo build --release --locked
./target/release/musicctl-gui                   # uses `musicctl` from PATH and its config
./target/release/musicctl-gui -c other.toml     # another musicctl config
MUSICCTL=/path/to/musicctl ./target/release/musicctl-gui
```

`./install.sh` installs it and adds it to your application menu (rofi, GNOME, KDE...), with its icon.
In a source checkout it builds it first.
It installs into `~/.local` only.

It runs on X11 and Wayland, and needs no GPU. Arabic needs a font that has it, such as Noto Sans Arabic.

## Use

- Pick the library or a playlist on the left.
- **Search** finds words in tags and lyrics, in the whole library (at most 500 results).
- **Filter** narrows what is shown, in musicctl's filter language: `genre:rap plays>3`.
  `musicctl query` lists the fields. Press Enter to apply; the filter stays until you clear it.
- Click selects a track and shows its tags and lyrics. Ctrl+click, Shift+click and Ctrl+A select more.
- **Play** plays the selection, or everything shown; a double-click plays one track. The player is
  the one musicctl chooses (`[play] player`). **Stop**, or closing the window, ends it.
- **Add to…** and **Remove…** change playlists. `musicctl undo PLAYLIST` reverts the last change.

## Missing

- Pause, seek, next, volume, and what is playing now.
- Players that need a terminal: use mpv, VLC or Audacious, not cliamp.
- Creating, renaming, reordering and undoing playlists; sync, downloads, recommendations, settings.
- A second entry of the same track in a playlist: it is shown once, and removed with the first.
- Playing a selection of thousands of tracks: the command line gets too long and an error says so.
  Playing a whole playlist or the unfiltered library has no limit.
- A mirrored layout for right-to-left languages. The text itself is shaped and ordered correctly.
- Release binaries for anything but x86-64 Linux.

## Development

```sh
cargo fmt --check && cargo clippy --all-targets --locked -- -D warnings && cargo test --locked
```

`src/client.rs` holds the `Client` trait, the only way to the library, and `Subprocess`, which
implements it with the command. A JSON-RPC client can replace it without changes to the window in
`src/app.rs`.

The toolkit is [CPUI](https://github.com/DEEIX-AI/cpui) (Apache-2.0), pinned to 0.4.0. It is young,
and its 0.x minor versions may break the API: read its changelog before upgrading.
