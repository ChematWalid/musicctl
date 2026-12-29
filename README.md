# musicctl

Manage a local music library (one deduplicated `Tracks/` pool and many playlists) and keep those playlists in sync across music players and services.

> Status: v1 plan complete (phases 0–8). **Day-to-day guide & cheatsheet: [docs/GUIDE.md](docs/GUIDE.md)** · full reference: [SPEC.md](SPEC.md).

## Install

**Windows 10 and 11:** download `musicctl-*-windows-setup.exe` from the [releases](https://github.com/ChematWalid/musicctl/releases)
and start it. It has the GUI, the command and all they need, and offers to install the programs that play and download:
[docs/WINDOWS.md](docs/WINDOWS.md). Windows warns about an unknown publisher, because the file is not signed.

**Linux:**

```sh
uv tool install -e . --force
```

Or install the wheel of a [release](https://github.com/ChematWalid/musicctl/releases): `uv tool install ./musicctl-*.whl`. The desktop GUI is in the same place (see [gui/README.md](gui/README.md)).

It needs Python 3.12.7 or later, but not 3.13.0. If yours is older, as on Ubuntu 24.04, uv fetches a newer one for
musicctl alone.

This installs two commands: `musicctl` and `spotify-sync` (an alias of `musicctl sync spotify`, kept for the systemd timer).

External tools used at runtime: `spotdl` (its own uv env), `yt-dlp`, `ffmpeg` with its `ffprobe`, a player such as `mpv`, and optionally `cliamp` and `rmpc`/MPD. On X11 the GUI needs libxkbcommon-x11 (Debian and Ubuntu: `libxkbcommon-x11-0`, Arch and Fedora: `libxkbcommon-x11`).

A newer version later: `musicctl update`, or Settings → Updates in the GUI. It is checked and tried before it takes the
place of the old one, and `musicctl config set update.mode auto` lets musicctl do that by itself
([docs/GUIDE.md](docs/GUIDE.md#a-new-version-of-musicctl)).

## Quick start

```sh
musicctl add 'Juno Reed - Harbour' -p Liked --at start
musicctl like                          # the song that plays, into Liked; also: unlike, liked
musicctl reveal "Artist - Title.mp3"    # shows the file in the file manager
musicctl list Liked
musicctl search ketle                     # finds "kettle"; --group: artists, albums and playlists too
musicctl list Liked --sort artist            # playlist sort Liked artist: for good
musicctl list --playlists --sort last_played  # also name, tracks, duration, plays, updated, created, artists
musicctl "list Liked | sort artist | play"
musicctl recommend --from Liked --size 15 --save
musicctl merge Gym Party -p Combined --no-dupes
musicctl sync              # mirror configured Spotify playlists (what the daily timer runs)
musicctl "sync spotify ; from library where added<7 order by plays limit 20 | add New"   # a small language (docs/GUIDE.md)
```

## First steps, and another place for the music

```sh
musicctl setup                          # asks where the music goes, for songs you have, and what else you want
musicctl library                        # both folders, their size, the free space, and what is wrong with them
musicctl library add ~/Downloads/Albums # songs from any folder; the files there stay as they are
musicctl library move /mnt/big/Music    # everything to another place or disk; -n only says what would happen
```

A move compares every copy with its original before the old file is deleted. Broken off, the same command goes on.

Configuration: `~/.config/musicctl/config.toml` (falls back to `~/.config/spotify-sync/config.toml`; `musicctl config migrate` copies it over, `musicctl config init` writes the example). See SPEC.md §2.

## Players and apps

`musicctl players` shows which players are kept in sync. Every playlist change updates
the enabled ones automatically:

| Sink | Default | What it does |
| --- | --- | --- |
| cliamp | on | re-imports changed playlists |
| mpd | on (with `mpd_playlists_dir`) | `.m3u` for MPD/rmpc/ncmpcpp + `rmpc update` |
| cmus | on if `~/.config/cmus` exists | cmus playlist files |
| termusic | on if configured | checks that termusic's `music_dirs` cover the library |
| audacious | off | `.audpl` playlists |
| folder | off | XSPF/PLS/M3U/JSPF/CSV copies for VLC, mpv, Strawberry, Nuclear... |
| device | off | phone folder (Syncthing): original or converted (`transcode`) audio + relative `.m3u8` |
| subsonic | off | Navidrome/Gonic playlists via API |
| jellyfin | off | Jellyfin playlists via API |

Configure them under `[sinks.<name>]` (see [`musicctl/config.example.toml`](musicctl/config.example.toml)).
Server passwords/tokens go in env vars (`MUSICCTL_SUBSONIC_PASSWORD`, `MUSICCTL_JELLYFIN_TOKEN`)
or `~/.config/musicctl/secrets.toml` (chmod 600), never in config.toml.

Playlist files from other apps, and audio files for the library: `musicctl import FILE` (or drop them on the window) and `musicctl export NAME -f xspf|pls|m3u8|jspf|csv`.

## Your songs on the phone

`musicctl phone on` lets a music app on the phone ([Tempus](https://github.com/eddyizm/tempus),
[Amperfy](https://github.com/BLeeEZ/amperfy), [Subtracks](https://github.com/austinried/subtracks)) play your songs and
playlists from this computer, through Tailscale or in the network at home. Likes and plays come back. It was tried
with Tempus on an Android phone in the network at home, not through Tailscale or with an iPhone yet. How: [docs/GUIDE.md](docs/GUIDE.md#your-songs-on-the-phone).

## YouTube Music and Metrolist

Metrolist streams from YouTube Music, so the way to get local playlists onto the phone is to push them to your account:

```sh
musicctl auth ytmusic --clipboard  # once: copy a 'browse' request's headers in DevTools first
musicctl push ytmusic Liked Party  # or --all; re-running replaces the same playlists
```

To bring edits made on the phone back, run `musicctl pull ytmusic Liked` (also `subsonic`, `jellyfin`; `--remove` also applies removals). Pull before you push: a push replaces the remote playlist.
To push automatically on every change, set `[sinks.ytmusic] enabled = true`.
To mirror YouTube Music playlists into the local library, set `[ytmusic] playlists = ["library"]` and run `musicctl sync ytmusic`.

## Genres

spotDL rarely writes genre tags. `musicctl tag genres` fills them from MusicBrainz (no account
needed) and Last.fm (if configured), cached per artist; `-n` previews without writing. Set
`[tagging] auto_genres = true` to tag new downloads after each sync.

`musicctl tag clean` removes "(Official Video)" and the like from tags and fills missing albums and
years, `tag cover` embeds missing art, and `tag gain` writes ReplayGain tags (needs ffmpeg).
`musicctl duplicates` finds the same song stored in several files; `--merge` keeps the best one.

## Smart playlists

Define rules in config.toml, or with `musicctl smart save NAME --rule JSON` (`musicctl smart starters` has
examples), and they rebuild after every sync and scrobble:

```toml
[smart."On Repeat"]
played_min = 3
played_within_days = 30
sort = "plays"
limit = 50
```

`musicctl smart preview` shows the result without writing; `musicctl smart refresh` writes it.

## Listening history and scrobbling

```sh
musicctl home                          # what to put on now: go on, on repeat, long not heard, new
musicctl artist "Juno Reed"            # albums and songs of an artist; also: artists, album, albums
musicctl history                       # recent plays, of every player
musicctl history import my_spotify_data.zip   # the years before, from Spotify's “Extended streaming history”
musicctl stats --source listenbrainz   # top songs/artists from any provider
musicctl stats forgotten trends        # also: genres, decades, streaks, coverage, all
musicctl wrapped                       # your year in music; --save makes the playlist “Top Songs 2026”
musicctl scrobble                      # send new cliamp plays to ListenBrainz / Last.fm
```

Set `[listenbrainz] user` (token in `MUSICCTL_LISTENBRAINZ_TOKEN` or secrets.toml) and/or
`[lastfm] user` (+ `musicctl auth lastfm`). Enable `contrib/systemd/musicctl-scrobble.timer`
to scrobble every 30 minutes. cliamp remembers only its last 200
songs, so musicctl keeps a copy of its plays. `musicctl timer enable watch` counts what mpv, VLC, Audacious and cliamp
play all the time, and scrobbles it live (`musicctl watch` does it in a terminal).

## Everyday tools

```sh
musicctl doctor --fix           # find and repair broken entries, links, stale pins, open credentials
musicctl undo                   # revert the last playlist change (again = redo)
musicctl undo Gym --list        # how it was before each change; `undo Gym --to VERSION` goes back to one
musicctl -n sync                # what a sync would download, add and delete; also: pull, push, doctor --fix
musicctl playlist rename A B    # also: create, delete, move and drop songs by position
musicctl playlist pin Gym       # keep it at the top of the window's list; unpin takes it down
musicctl backup                 # one portable file with everything but audio and logins (restore FILE brings it back)
musicctl play                   # pick a playlist with fzf, play it in mpv/cliamp/vlc
musicctl play Liked --background   # play without a terminal; other players are paused
musicctl play --resume          # go on with the last list where it stopped
musicctl play --url URL --background   # listen to a YouTube song without saving it; `player stop` brings the list back
musicctl player toggle          # pause or resume; also next, previous, seek +30, volume 60, mute, stop
musicctl player shuffle smart   # or off, on; `player repeat off|all|one`: both stay on for the next list
musicctl play Liked --next      # play it after this song; --queue: after all that was added before
musicctl player queue           # what plays next; also queue jump N, remove N, move N TO, clear, undo
musicctl completion zsh --install   # completes commands, flags, songs, artists, playlists, settings, filters...
```

### Media keys

What `musicctl play` and the window play in mpv is on the desktop's media bus (MPRIS) as `musicctl`: the
keys on the keyboard, headsets, lock screens and media widgets control it, with title, album and cover.
It needs Linux with a session bus, and no plugin. GNOME, KDE and others pass the keys on by themselves;
in i3 or Sway bind them to `playerctl`:

```
bindsym XF86AudioPlay exec --no-startup-id playerctl play-pause
bindsym XF86AudioNext exec --no-startup-id playerctl next
bindsym XF86AudioPrev exec --no-startup-id playerctl previous
bindsym XF86AudioStop exec --no-startup-id playerctl stop
```

When several players are open (a browser and VLC are players too), `playerctl` takes the first one it
finds, which may be the wrong one. Two ways out:

- `playerctld daemon`, started with the desktop: the keys go to the player that was used last.
- `playerctl -p musicctl,%any play-pause`: musicctl when it plays or is paused, else any other.

Stop ends the player; `musicctl play --resume` goes on. With the plugin `mpv-mpris`, mpv is there itself, as
`mpv`, and `musicctl` leaves the bus. If the keys do nothing, the reason is in
`$XDG_RUNTIME_DIR/musicctl/*/media-keys.log`.

Long operations (downloads, tag scans, pushes, exports to devices) show a progress bar with ETA.

## Scripting

Every command accepts `--json` and then prints a single envelope:

```json
{"ok": true, "command": "list", "data": [...], "error": null, "meta": {"version": "0.4.2", "dry_run": false, "warnings": []}}
```

On failure `ok` is false and `error` holds `type`, `message` and `exit_code`.

`musicctl activity` shows what was done: by you, the desktop app and the timers. `musicctl cover FILE`
gives the album art of a song as an image file.

`musicctl serve` answers the same commands as JSON-RPC on localhost, without the start-up time
(protocol in [SPEC.md](SPEC.md)).

## Help in the terminal

- `tldr musicctl` — custom tealdeer page: `ln -s ~/.local/share/musicctl/contrib/tldr/musicctl.page.md ~/.local/share/tealdeer/pages/`
- navi (Ctrl+G) — cheats with playlist pickers: `ln -s ~/.local/share/musicctl/contrib/navi/musicctl.cheat ~/.local/share/navi/cheats/`

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Partial failure, no matches, or an unreadable state file |
| 2 | Invalid arguments or missing input/playlist |
| 3 | Something else changes the library or downloads (`--lock-timeout` to wait longer) |
| 130 | Interrupted, or a cancelled job of `serve` |

`sync` returns 1 when a source returned nothing or a song failed to download for the first time. Songs that keep failing (3 times) are only retried weekly (`download_failures.json`); every sync still names them, `musicctl doctor` lists them, and both say why and how to add another video.

## Concurrency

Every command that changes the library holds an exclusive lock on `<state_dir>/sync.lock`. `spotify-sync` uses the same lock, so edits never interleave with the daily sync. While songs are downloaded it is free: only the writing holds it, and downloads wait for each other. Commands that only read the library (`list`, `diff`, `stats`, `history`, `export`, `players`, `push`, `smart preview`, `doctor` without `--fix`...) and `--dry-run` skip the lock.

## systemd

`musicctl timer enable daily` makes a playlist of about 20 new songs every day, "Monday Recommendation" and so on
(`--at 07:30` for a time of day; `timer status daily` says when it runs next and how it went; `timer disable daily`
removes it). Units that you copied yourself keep working and are not changed. `musicctl recommend days` shows from
which date each playlist is, what it is based on and when its songs go; `musicctl recommend keep` makes one yours. Its songs stay in
your library unless you choose `recommend.daily_after = "delete"`, see the guide.

Unit files to copy by hand, also for the daily sync, are in [`contrib/systemd/`](contrib/systemd/).

## Development

The rules of the code are in [CONTRIBUTING.md](CONTRIBUTING.md).

```sh
uv sync --group dev
uv run pytest && uv run ruff check . && uv run mypy musicctl
```

### Releasing

1. Set the same version in `pyproject.toml`, `musicctl/__init__.py`, `gui/Cargo.toml` and `gui/src/state/news.rs`, which also has the line that the GUI shows after the update, then run `uv lock` and `cargo check` in `gui/` to update the lock files.
2. Merge it, start a complete run on that commit and wait until it is green, as [CONTRIBUTING.md](CONTRIBUTING.md#what-runs-on-github) says, and try the build: `gh workflow run release.yml` (publishes nothing).
3. Tag that commit and push the tag: `git tag v0.2.0 && git push origin v0.2.0`. The workflow builds the wheel, the sdist, the Linux GUI and the Windows installer, and publishes them with checksums as a GitHub Release. A tag that differs from the versions fails.
