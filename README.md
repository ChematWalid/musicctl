# musicctl

Manage a local music library (one deduplicated `Tracks/` pool and many playlists) and keep those playlists in sync across music players and services.

> Status: `0.1.0`, being rebuilt toward v1. See [SPEC.md](SPEC.md) for current behaviour.

## Install

```sh
uv tool install -e . --force
```

This installs two commands: `musicctl` and `spotify-sync` (an alias of `musicctl sync spotify`, kept for the systemd timer).

External tools used at runtime: `spotdl` (its own uv env), `yt-dlp`, `ffprobe`, and optionally `cliamp` and `rmpc`/MPD.

## Quick start

```sh
musicctl add 'Chase Atlantic - Swim' -p Liked --at start
musicctl list Liked
musicctl recommend --from Liked --size 15 --save
musicctl merge Ezikiel YA -p Combined --no-dupes
musicctl sync              # mirror configured Spotify playlists (what the daily timer runs)
```

Configuration lives in `~/.config/spotify-sync/config.toml`. See SPEC.md §2.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Partial failure, no matches, or an unreadable state file |
| 2 | Invalid arguments or missing input/playlist |
| 3 | Library locked by a running sync (`--lock-timeout` to wait longer) |

`sync` returns 1 when a source returned nothing or some downloads failed.

## Concurrency

Every command that changes the library holds an exclusive lock on `<state_dir>/sync.lock`. `spotify-sync` uses the same lock, so edits never interleave with the daily sync. Read-only commands (`list`, `diff`, `stats`) and `--dry-run` skip the lock.

## systemd

Unit files for the daily sync and the daily recommendation are in [`contrib/systemd/`](contrib/systemd/).

## Development

```sh
uv sync --group dev
uv run pytest && uv run ruff check . && uv run mypy musicctl
```
