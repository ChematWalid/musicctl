# `tarab` & `spotify-sync` — Technical Specification

**Version:** `0.5.2`  
**Language:** Python 3.12.7 or newer, without 3.13.0 (stdlib + `spotdl`/`yt-dlp`/`ytmusicapi`/`ffmpeg` CLI/venv integrations)  
**Entry points:**
- `~/.local/bin/tarab`
- `~/.local/bin/spotify-sync`

---

## 1. System Architecture

`tarab` and `spotify-sync` share a single source-of-truth audio pool and configuration:

```text
Songs/                          # wherever `[paths]` says
├── Tracks/                     # Deduplicated audio files + .lrc synced lyrics
│   ├── Artist - Title.mp3
│   └── Artist - Title.lrc
└── Playlists/                  # Per-playlist hardlinks + .m3u8 files
    ├── Gym/                # Hardlinks -> ../Tracks/*.mp3 (0 duplicate bytes)
    ├── Gym.m3u8            # Relative paths (../Tracks/...) in exact order
    └── ...

~/.mpd/playlists/               # MPD-relative .m3u files for rmpc
~/.config/cliamp/playlists/     # cliamp local TOML playlists (auto-refreshed)
~/.local/state/tarab/
├── tracks_index.json           # Spotify song_id -> filename in Tracks/
├── merged_files.json          # Merged duplicate -> file that replaced it
├── trash/<time>/              # Files that `duplicates --merge` replaced (emptied only by `library empty-trash`) or that went with a day (also after `daily_trash_days`), and `contents.json`, the list of them
├── daily.json                 # The daily playlists: when, from what, what each downloaded; and songs that stay
├── favourites.json             # Playlists at the top of the window's list
├── playlist_covers.json        # Pictures that were chosen for playlists; the files are in playlist_covers/
├── local_additions.json        # Locally added/pinned tracks preserved by spotify-sync
├── last_played.json           # The last list, the song in it and the second (`tarab play --resume`)
├── player.json                # Volume, mute, shuffle and repeat for the next player
├── activity.jsonl             # What Tarab did (`tarab activity`), bounded, mode 600
├── covers/                    # Cache of embedded art (`tarab cover`)
├── update/                     # New versions of Tarab: `known.json` (the last look, and how the last update went) and the files of a version
├── update.lock                 # Who updates Tarab
├── sync.log                    # Rotating log (5 MiB)
├── downloads.lock              # Who downloads songs; taken before sync.lock
└── sync.lock                   # flock() lockfile of everything that changes the library
```

### Package Layout (`~/.local/share/musicctl/tarab/`)

Layers depend downwards only: `cli` → `commands` → `ops`/`services` → `core`. Players and
services sit behind interfaces; `app.py` is the only module that wires them together.

| Package / module | Responsibility |
| :--- | :--- |
| `cli.py` | Parser assembled from the command registry, dispatch, error → exit code, library lock |
| `global_options.py` | The options that every command takes |
| `app.py` | Composition root: builds `App` (config + `PlaylistStore` + enabled sinks) |
| `phone/` | The library for music apps on the phone, by the Subsonic API: `transport` (HTTP, `patience` with slow clients), `limits`, `login`, `endpoints` (all that can be asked), `answers` (XML and JSON). Knows no command, see `the_phone_reaches_no_command` in `tests/test_architecture.py` |
| `server/` | JSON-RPC daemon of `tarab serve`: `service` (the methods), `jobs`, `rpc` (errors, parameters), `transport` (HTTP and the event stream), `serving` (start, stop, state file) |
| `events.py` | `EventHub` (a bounded queue per client) and `EVENT_SOURCES`, which watch for changes while a client listens |
| `recording.py` | Records each run in the activity log (`core/activity.py`), without its secrets |
| `registry.py` | Generic `Registry[T]` used by every extension point, with entry-point plugin loading |
| `plugins.py` | Loads the user's plugin directory into the registries (trust checks, rollback) |
| `errors.py` | Typed exceptions carrying exit codes |
| `commands/` | One module per subcommand, each registering a `CommandSpec` |
| `packaging/windows/` | The installer for Windows: `build.ps1` packs the window and the command (PyInstaller, one folder) and makes the setup file (Inno Setup, one user, no administrator); `try.ps1` installs the first release on a clean machine, updates it, repairs it, goes back, and lets that version update itself (`try-update.ps1`). See [docs/WINDOWS.md](docs/WINDOWS.md) |
| `packaging/` | For the trials of an update on GitHub: `releases.py` stands in for its releases on this computer, `set_version.py` makes a "next" version, and `try_update.py` updates a clone in a made-up home. `gui/click-through/linux_update.py` does it in the GUI |
| `platform/` | What depends on the operating system: one module per job (`locks`, `files`, `links`, `names`, `folders`, `processes`, `programs`, `text`, `players`, `ipc`, `media`, `timers`, `file_manager`), which takes the same functions from `posix/` or `windows/`. `programs.find_program` is the only way to look for a program: it first adds to the PATH what was installed since Tarab started (on Windows the PATH in the registry and the folders of mpv and VLC, elsewhere `~/.local/bin` and the folders of Homebrew). It is below `core/`, and nothing else may ask which system it is |
| `core/` | `config`, `models` (`PlaylistEntry`, `TrackResult`), `naming`, `positions`, `fsutil` (atomic writes, links), `store` (canonical playlists), `lock`, `manifest` (pins) |
| `formats/` | Playlist formats (`PlaylistFormat` over `TrackRef`): `m3u` (M3U/M3U8, also the store's canonical format), `pls`, `xspf`, `jspf`, `csv` (Exportify/TuneMyMusic/Soundiiz/generic) |
| `sinks/` | Player/app/server mirrors (`Sink`): `mpd`, `cliamp`, `cmus`, `termusic`, `audacious`, `folder` (any format, for VLC/mpv/Strawberry/Nuclear), `device` (Syncthing folder), `subsonic` (Navidrome API), `jellyfin` (REST); shared `http`, `device_files` (what Tarab put on the device), `remote_match` (id cache) |
| `remotes.py` | `Remote` registry (services whose playlists can be read: `ytmusic`, `subsonic`, `jellyfin`) and the base state of the last push/pull (`<state_dir>/remotes/<service>/<playlist>.json`) |
| `core/secrets.py` | Secrets from `TARAB_*` env vars or `~/.config/tarab/secrets.toml` (never config.toml); programs get them by stdin or their environment, never as arguments |
| `download/` | Resolver chain + URL providers (`youtube` via yt-dlp, `spotify` via spotDL), `probe`, `local` reuse |
| `core/copying.py` | Copies that are read back and compared |
| `ops/library/` | The folders of the library: `folders` (show, use), `checking`, `plan`, `moving`, `afterwards`, `clearing` (the only part of a move that deletes), `adding` |
| `ops/` | Playlist operations on the store: `edit` (add/remove), `playlists` (create/rename/delete), `entries` (move/sort/drop), `move_into` (from one playlist to another), `listing` (all playlists with what is known of them), `transform` (insert/merge/dedupe/slice/shuffle/diff), `pull` (three-way comparison with a remote playlist), `importing`, `exporting`, `batch`, `undo`, `duplicates`, `audio_duplicates` (same song in several files), `days` (what becomes of the songs of a day), `keep_day`, `trash` (songs that left the library, and the way back) |
| `services/` | `home` (the sections of the start page, a registry), `recommend` (ytmusicapi), `suggestions` (the last ones, and those the user does not want), `daily` (the playlist of each day), `daily_from` (what it is based on), `daily_runs` (`daily.json`), `daily_cleanup` (which of its songs may go), `timers` (systemd), `mpv_setup` (what mpv is told when it starts), `player` (starts players), `control/` (`state`: what a player does; `mpv` and `mpris`: how to reach one; `players`: which one; `actions`; `start`; `preview`: songs that are not in the library; `following`), `mpris` (the players on the session bus), `mpris_server/` (puts Tarab's mpv there, for media keys), `modes` (shuffle, repeat, mute), `place` (a list and what changes make of it), `queue` (applies that to mpv), `shuffle` (random orders), `last_played`, `player_settings`, `stats`, `wrapped/` (the review of a year, one module per chapter), `watch` (MPRIS listener), `listening` (what counts as a play), `ytmusic` (auth + push), `accounts` (state of the logins, logout), `covers` (embedded art and its cache) |
| `history/` | `HistoryProvider` registry: `all` (every local play), `cliamp` (with those it has dropped), `mpris` (plays recorded by `watch`), `phone` (told by an app on the phone), `imported`, `listenbrainz`, `lastfm`; `journal` (the files of plays), `scrobble` (cursors per target and source), `stats` (top lists, plays per library file) |
| `sources/` | Remote playlist sources (`Source`): `ytmusic` (ytmusicapi + yt-dlp), `spotify` (spotapi for public playlists, spotDL for the rest and for downloads; helper scripts run in spotDL's interpreter) |
| `settings/` | The one description of the settings, for `config options`, `config set` and the window |
| `updates/` | New versions of Tarab itself: `source` (the only place that asks GitHub, and builds its addresses), `release` (the answer, checked), `memory` (`<state_dir>/update/known.json`), `files` (getting and checking), `kinds` (the ways to be installed: `with_setup`, `with_uv`, `clone`), `swap` (the new environment takes the place of the old one, and back), `gui`, `gui_alone` (the update when only the GUI is old), `installed` (what is outdated: the command, the GUI or both), `idle`, `mode` (the setting and its timer), `looking`, `installing` |
| `themes/` | The looks of the GUI: `fields` (the one table of what a theme can say), `ready/` (the themes of Tarab, as files), `file` (reading and checking a file, which may be from anybody), `store` (which ones there are), `readable` (what is hard to read, and the nearest colours that are not), `changes` (writing, and undo), `editing`, `describe` (all of it for the GUI) |
| `health/` | `Check` registry for `doctor`: `binaries`, `playlist-entries`, `playlist-links`, `orphans`, `duplicates`, `pins`, `lock`, `secrets`, `missing-songs`, `lost-links` (each with optional `fix`) |
| `core/snapshots.py` | Previous playlist contents and pins (last 20 per playlist) for `undo` |
| `tagging/` | `GenreProvider` registry (`musicbrainz`: artist search tags ∩ official genre list, 1 req/s; `lastfm`: artist top tags); `genres` (per-artist cache, in-place ID3/Vorbis writes); `fill` (`TAGGERS`: clean, cover, gain), `edit` (the tags of one song, and undo), `releases` (album/year lookup), `write` (tags per format) |
| `lyrics/` | `lrc`, `words` (enhanced LRC, syllable estimate), `files` (USLT/SYLT/.lrc/.words.lrc, spotDL SYLT repair), `sources/` (`LyricSource` registry: `lrclib` lines, `netease` words+lines), `fix` (embed → lines → words pipeline, miss cache), `player` (cliamp follower), `live` (curses karaoke), `plugin` + `cliamp_lyrics.lua` (cliamp visualizer), `transcribe` (whisper.cpp fallback), `embedded` (the tags of every format), `origins` (who the lyrics are from; what was edited or removed by hand, which every fetcher asks), `told` (lyrics as data), `by_hand` (edit, remove, undo) |
| `ui/rtl.py` | Arabic shaping + right-to-left visual order for terminals without bidi |
| `language/` | The language of queries and filters: `syntax` (tree, positions, error text), `lexer`, `parser`, `expr` (`FIELDS` and the filter check) |
| `query/` | Pipelines: `checker` (tree → plan), `evaluator`, `explain`; `base` (`Stage`, `STAGES`, `Run`), the built-in stages in `sources`, `filters`, `duplicates` and `actions`, registered by `stages`; `playing` (the options of `play`), `text` (track lists as text, stdin); `expr` only for plugins |
| `transcode.py` | One-file ffmpeg conversion (`Profile`), used by the `device` sink |
| `backup/` | Portable backup archive: `layout` (names and places), `config` (secret scrubbing, merging), `state` (checks, merging), `create`, `archive` (reading, all checks), `restore` (`core/toml.py` writes and edits TOML) |
| `search.py` | SQLite FTS5 index over tags and lyrics; `services/finding.py` ranks and groups what it finds, `core/spelling.py` corrects words |
| `smart/` | `rules` (validated `SmartRule`), `context` (`Candidate`, `EvalContext` with lazy tags/plays/membership), `engine` (registered filter functions), `sorting` (the orders of songs), `tags` (mutagen + mtime cache), `refresh`, `starters` (ready-made rules), `warm` (data `serve` keeps in memory) |
| `core/jobs.py` | `Job`: progress and cancel for the command running in this context, its child processes (`Popen`, `run`) and threads (`JobThreads`) |
| `core/progress.py` | `StepProgress` callback type; rendered by `ui.progress.StepBar` (percentage, elapsed, ETA) |
| `sync/` | Source-agnostic sync engine, tracks index, matching, rotating `sync.log` |
| `entrypoints.py` | `spotify-sync` console script → `tarab sync spotify` |
| `inputs/` | Batch CSV/JSON parsers |
| `ui/` | `output` (JSON/text), `progress`, `prompt` |

---

## 2. Configuration (`~/.config/tarab/config.toml`, falling back to `~/.config/spotify-sync/config.toml`)

Tarab was called `musicctl` until 0.4.2. Where only a folder of that name is, `~/.config/musicctl` or `~/.local/state/musicctl`, it is the one that counts, and nothing is moved (`platform/former.py`). Whoever had one of them, or has `~/Music/musicctl`, also has the library there by default. [The guide](docs/GUIDE.md#from-musicctl-to-tarab) has all that still knows the former name.

Both tools read `[paths]`, `[download]`, and `[sync]`:

- `paths.tracks_dir` — default `~/Music/Tarab/Tracks`
- `paths.playlists_dir` — default `~/Music/Tarab/Playlists`
- `paths.state_dir` — default `~/.local/state/tarab`
- `download.format` — `mp3` (also supports `opus`, `flac`, `m4a`, `ogg`, `wav`)
- `download.bitrate` — `320k`
- `download.audio_providers` — default none (spotDL decides), e.g. `["youtube-music", "youtube"]`
- `download.lyrics_providers` — default none (spotDL decides), e.g. `["synced", "musixmatch", "genius"]`
- `download.extra_args` — default none, e.g. `["--generate-lrc"]`
- `sync.link_mode` — `"hardlink"` (or `"symlink"`, `"m3u"`)
- `sync.mpd_playlists_dir` — default none, e.g. `"~/.mpd/playlists"`
- `plugins.enabled` — default `true`; `false` stops loading the plugin directory
- `update.mode` — new versions of Tarab: `ask` (default), `auto` or `off`
- `gui.theme` — the look of the GUI, default `Tarab`; `gui.brightness` — `desktop`, `light` or `dark`; `gui.accent` — `theme`, `cover` or a colour like `#1a7f5a`
- `gui.font`, `gui.title_font` — the fonts of the GUI for all texts and for titles, from its next start on: the name of an installed family with Latin letters, default `""` (the usual one). Letters that it does not have come from the usual fonts, and all do if it is not installed
- `spotify.ignore_playlists` — list of Spotify playlist URLs/IDs skipped during daily sync

---

## 3. Local-Additions Manifest (`local_additions.json`)

When `tarab` adds, merges, slices, or recommends tracks into a playlist (unless `--no-pin` is passed), it records the entry in `~/.local/state/tarab/local_additions.json`:

```json
{
  "Liked": [
    {
      "file": "Juno Reed - Harbour.mp3",
      "title": "Juno Reed - Harbour",
      "duration": 145,
      "position": "start",
      "added_at": "2026-11-28T11:24:16+00:00"
    }
  ]
}
```

During `spotify-sync`:
1. Spotify tracks are resolved and ordered first.
2. Any pinned entries in `local_additions.json` whose audio files exist in `Tracks/` are merged into `resolved_entries` at their recorded `position` (`start`, `end`, or 1-based index).
3. `spotify-sync` never deletes or unlinks pinned tracks on daily syncs.

---

## 4. Downloader & Progress Pipeline (`download/`, `ui/progress.py`)

1. **Local reuse:** Checks `Tracks/` using Unicode-safe normalization (`normalize_key`, preserving Arabic/Japanese/Cyrillic letters & digits) requiring the primary artist to be one of the credited artists and the whole title to match (ignoring noise such as `(Official Audio)`, `(2011 Remaster)` or `(feat. X)`, and a leading "The"). Another version is another title: of `(Official Live Video)`, `(Live)` counts. A title without letters (`$$$`) compares as written. A file without ` - ` in its name must be the artist and the title, in any order. In the name of a new file, an artist of more than 80 bytes and a title of more than 140 are cut and end with six letters of their own, so that songs that begin alike stay apart. `sync` uses the same rule. Local files outside `Tracks/` are hardlinked or copied into it.
2. **YouTube URLs (`youtube.com`, `youtu.be`, `music.youtube.com`):** Runs `yt-dlp -x --audio-format <format> --audio-quality 0 --embed-thumbnail --add-metadata --newline --progress` and parses `[download] XX.X%` into the progress bar (`10%–90%`, plus `92%–100%` for conversion/tagging).
3. **Spotify URLs & `Artist - Title`:** Runs `spotdl` inside its `uv` Python environment with a runtime hook on `SongTracker.yt_dlp_progress_hook` and `SongTracker.update` to stream real byte-level `downloaded_bytes / total_bytes` progress (`20%–80%`) while preserving Spotify cover art, ID3 tags, and `.lrc` lyrics. The tags of the file are compared with what was asked for (`download/same_song.py`): another song or version is not kept (a file that was in the library before stays), and the search goes on as if `spotdl` had failed. A name that `spotdl` would take for more than words to search, such as a file, an option, a link or a whole library, is searched on YouTube only (`download/plain_words.py`).
   - Then `yt-dlp` searches YouTube (10 results, only the page of results). The surest result that is the same song is downloaded: title and artist, no other version (live, cover, remix, an hour of it...), and at most 30 seconds longer or shorter if the length is known. `download/video_titles.py` reads titles and channels: a channel "Artist - Topic" is the surest, then the artist's own, then any other. Without a known length, a video above 15 minutes is taken from a "Topic" channel only.
   - Words without " - " between artist and title (`Juno Reed Tide`) are only searched on YouTube, unless `--no-fallback-yt` is given: a page of results takes seconds, `spotdl` a minute or more. A video whose names are these words, in any order, is taken as above; the others are the choices, in the order of YouTube.
   - A video that is gone or blocked: the next one that fits is tried, at most three.
   - YouTube refuses this computer ("confirm you're not a bot", 429, a limit of requests): that says nothing about the song (`download/patience.py`). One song ends with a short error and the action `edit_settings`. A list waits 30, 120 and 300 seconds, each time asks again, and pauses 5 seconds before each song from then on. Then it asks no more: songs of the library are still added, and what is left has `later: true` in `failed` or `not_downloaded` and is counted as `left`, not as `failed`. `batch` returns `left` as rows for another batch. `sync` does not note these songs as failures, so the next one tries them. spotDL keeps YouTube's answer for itself, so yt-dlp asks for the video that spotDL names.
   - Tags: a file from yt-dlp gets the artist and title that were asked for. For a plain link they are those of the video without "(Official Video)" and the like; when YouTube knows only who uploaded it, a title "Artist - Title" names the artist. Suggestions also give the album and its cover, and rather the song than its video when YouTube Music has both.
   - `[download] cookies` (default: none) gives yt-dlp, spotDL and the previews in mpv a login: the name of a browser (`--cookies-from-browser`) or a file (`--cookies`). On Windows only Firefox is offered, since the others lock and encrypt their logins. The login itself is never read, logged or shown by Tarab.
   - A title in other letters than the one asked for (Arabic for Latin, or the reverse) cannot be compared. If artist and length fit, it is the first of the choices ("its title is in other letters"). It is taken by itself only from the channel of the artist, with a known length at most 5 seconds off, when no other result is as sure. If the artist is in other letters too ("its names are in other letters"), it comes next among the choices and is never taken by itself. Nothing is transliterated, and spellings are not guessed.
   - None fits: nothing is downloaded, and the closest results are named with their addresses. Where nobody can choose (`sync`, `import`, suggestions, daily playlists, `batch`), the message has the command that adds the closest one: `tarab add LINK --artist=... --title=... -p PLAYLIST`. With these names the file is found again by what asked for it. A link is always taken as it is.
   - `sync` from Spotify compares the files that `spotdl` wrote in the same way, with the length; one that is another song is deleted and counts as a failed download.
4. **Label and length:** `Artist - Title` and `duration` in seconds are read from the tags of the resulting file with mutagen; no other program is needed.

---

## 5. CLI Reference (`tarab`)

### Global Options (work before or after `COMMAND`)
- `-c, --config PATH` — Custom `config.toml`. It must exist (exit `2`); only `config init`, `edit` and `path` accept a new file. Without `-c`, a missing config means defaults.
- `-n, --dry-run` — Preview without modifying files or calling `cliamp`/`rmpc`
- `-v, --verbose` — Debug logging
- `-q, --quiet` — Errors only
- `--lock-timeout SECONDS` — Wait this long for another change of the library, or for other downloads, to end (default `10`)
- `--json` — Machine-readable output: exactly one JSON object per run,
  `{"ok": bool, "command": str, "data": <command result>, "error": {"type", "message", "exit_code", "action", and "setting", "folder" or "line" when it is about one} | null, "meta": {"version", "dry_run", "warnings", "actions"}}` (actions: [docs/GUIDE.md](docs/GUIDE.md#what-a-message-leads-to-for-programs)); some commands add to `meta`, see there;
  a dry run of `sync`, `pull`, `push`, `doctor --fix` and `duplicates --merge` adds `would`, what it would change: `[{"what" (follows "would"), "items": [name], "deletes" (something would be gone afterwards, here or on the service)}]`, `[]` for nothing (`ui/planned.py`);
  `ok` is true when the exit code is 0 (progress bars are hidden); without an error of its own, `error.message` is the last of the `warnings`;
  wrong arguments give such an object too, with `command` `""` if there is none of that name
- `-V, --version` — Print version and exit

### Exit Codes
- `0` — Success
- `1` — Partial failure (e.g., some batch rows failed) or no matches found
- `2` — Invalid CLI arguments or missing input/playlist file
- `3` — Library or downloads locked by another run (see `--lock-timeout`)
- `130` — Interrupted with Ctrl+C, or a job of `serve` that was cancelled

### Concurrency
Mutating commands hold an exclusive `flock` on `<state_dir>/sync.lock`, the same lock `spotify-sync` uses (which now waits up to 1 h instead of failing). Read-only commands (`list`, `diff`, `stats`) and `--dry-run` skip it.

Commands that download (`add`, `batch`, `import`, `pull`, `sync`, `recommend`, the stage `add`) hold it only while they write, so likes, playlists and tags can be changed meanwhile. They look again at what others may have changed: a song that was merged leads to the one that stayed, one that was deleted is left out with a warning, and songs for a playlist that was renamed or deleted go into a new one of that name, with a warning. From the first download until the songs are in their playlists they hold `<state_dir>/downloads.lock`, a sync from its start: only one of them downloads at a time, and the others say "Waiting for the downloads...". It is always taken before `sync.lock`. `library use`, `library move` and `restore` wait for it too.

`tag`, the stage `tag`, `lyrics fix`, and the genres and lyrics of a sync ask their services without the lock and take it for each file. A file that got its genre or lyrics meanwhile keeps them; `tag clean`, `cover` and `gain` leave a file that was changed meanwhile as it is and name it.

Songs that are not finished are in a hidden folder `.musicctl-download-…` in `Tracks/`. A finished one never replaces a file there. What a run that was killed left behind goes at the next download.

 All `.m3u8`/`.m3u` writes are atomic (temp file + rename).

### Subcommands

#### `tarab add`
Add a single track (or `--from-playlist`) to one or more playlists.
- Positional: `query` (YouTube URL, Spotify URL, local file path, or `'Artist - Title'`); without it, tracks are read from stdin
- `-a, --artist`, `-t, --title` — Explicit metadata
- `--from-playlist SRC [SRC ...]` — Add all tracks from existing playlist(s)
- `-p, --playlist, --into NAME [NAME ...]` — Target playlist(s) (required; created if missing)
- `--at POS` — `start` / `0`, `end`, 1-based index (e.g. `5`), or negative index (e.g. `-1`). Default: `[library] add_to`, `"top"` (if not set) or `"bottom"`. Every way to add asks it: `add`, the stage `add`, `batch`, `merge`, `like`, `recommend -p` and `playlist move --into`. Several songs keep their order among each other. `sync`, `pull`, `import`, `recommend --save` and `--daily`, `slice` and smart playlists keep the order that they have
- Duplicate policy: interactive prompt in TTY by default, or `--no-dupes` (skip), `--force` (allow), `--move` (reposition existing entry)
- `--yt` — Search on YouTube only, not with `spotdl`
- `--no-fallback-yt` — Search with `spotdl` only (not together with `--yt`)
- `--no-pin`, `--no-refresh`
- No result is the song: exit code 1, and `data` is `{"track": null, "choices": [{"title", "channel", "seconds", "url", "why", "cover"}], "not_downloaded": [row]}`, the closest first (at most 5); `url` can be `""`, and so can `why` after a search for some words. `cover` is the picture of the video in `<state_dir>/choices/` (the last 100 are kept) or `null`. The row is as in `data.failed` of `batch`, with the `playlist`; in `activity` the run has `missing` 1

#### `tarab batch`
Batch download and add from a `.csv` or `.json` file.
- Positional: `file` (`.csv` or `.json`)
- `-p, --playlist, --into NAME [...]` — Default target playlist(s)
- `--at POS` — Default insert position (else as in `add`). Rows that name no position, or the same one, go one behind the other, in the order of the file
- `--no-dupes` / `--force` / `--move`, `--yt`, `--no-pin`, `--no-refresh`
- A row with a wrong position fails like one that is not found; the others are added
- `data.failed` lists the rows that were not added: `[{"row", "song", "why", "choices"}]`, with `choices` as in `add`

**CSV schema** (case-insensitive headers; `playlist` and `position` override CLI defaults per row):
```csv
url,artist,title,playlist,position
https://www.youtube.com/watch?v=...,Artist,Title,Liked;Party,start
,Juno Reed,Harbour,Gym,5
```

**JSON schemas supported:**
1. Array of track objects: `[{"url": "...", "artist": "...", "title": "...", "playlist": ["Liked", "Party"], "position": "start"}]`
2. Object with `tracks`: `{"name": "MyMix", "tracks": [...]}`
3. Exported Spotify playlist JSON: `[{"id": "...", "name": "Gym", "tracks": [{"id": "...", "title": "...", "artists": [...]}]}]`

#### `tarab import`
Create or extend playlists from playlist files: `.m3u`/`.m3u8`, `.pls`, `.xspf`, `.jspf`, `.csv`.
Audio files among them are copied into `Tracks/`, and added to a playlist only if `-p` names one; a file whose name another song has is refused.
- Positional: `FILE...`; `-p, --playlist, --into NAME` (default: file name), `--replace`, `--at POS` (default: `end`), `--no-dupes`/`--force`/`--move` (default: skip duplicates)
- Each track is resolved in order: file already in `Tracks/` → same filename in `Tracks/` → artist+title match → local audio file outside the library (hardlinked/copied into `Tracks/`) → download (URL provider, or spotDL/yt-dlp search) unless `--no-download`. `--yt` searches with yt-dlp only.
- A playlist file may be from somebody else, so nothing in it that is no audio file, or a link to something else, comes into the library, and no path on another computer (`\\host\share`) is opened. The same holds for `batch`. Audio files named on the command line may be on a network drive.
- `--no-pin`, `--no-refresh`
- Exit code `1` when some tracks stay unresolved (they are listed).
- `--json`: `imports` has a row for each playlist file; `songs` (or `null`) says of the audio files `copied`, `in_library`, `unresolved` and `playlist`.

#### `tarab export`
Write playlists for other players/apps.
- Positional: `NAME...` or `--all`; `-f/--format m3u8|pls|xspf|jspf|csv` (default: from `-o` suffix, else `m3u8`)
- `-o, --output PATH`: a file (single playlist), a directory (`<dir>/<name>.<ext>`, default `.`), or `-` for stdout
- Paths are relative to the output file unless `--absolute`.

#### `tarab home`
What to put on now, for the start page of the window; from what is on this computer, never from the network.
- `--json`: `{"greeting", "songs", "plays", "sections": [{"id", "title", "kind", "items", "reason", "made", "asks"}]}`; `songs` and `plays` are how many the library and the history have. At most 7 sections with 12 items. A section without content is left out; one that cannot be read is a warning.
- `kind` says what the items are: `songs` as in `list`, `playlists` and `days` as in `list --playlists`, `albums` as in `albums`, `recommendations` as in `recommend last`, and `continue`: one `{"title", "source" (null if it is gone), "label", "file", "seconds", "position", "tracks", "left"}`. A program skips kinds that it does not know.
- Built in: `continue` (`last_played.json`), `days` (also without items, while today's could be made), `recommended`, `on_repeat` (at least 2 plays in 30 days), `forgotten` (as in `stats`), `new` (30 days), `playlists` (those played last, then those changed last).
- `recommended` shows the songs of the last search (`suggestions.json`) that are not in the library and not dismissed; `made` is when they were found. It needs `[recommend] suggestions = true`, since looking for songs tells YouTube Music what you play and like. While that is not set, `asks` is true and there are no items; `false` hides the section. Nothing here looks for songs: the window runs `recommend --refresh-cache` once a day, if it is allowed.
- Plays come from `[history] source`. If that is a service, every play on this computer counts instead: a service would have to be asked.
- The stage `home ID` is a source with the songs of a section: `home on_repeat | play`.

#### `tarab recommend` (alias: `rec`)
Recommend songs via YouTube Music radio (`ytmusicapi`).
- `-s, --size N` — Number of recommendations (default: `15`)
- `--from PL [PL ...]` — Seed from specific playlist(s)
- `--from-history` — Seed from most-played songs (`[history] source` picks the provider)
- `--seed SONG [SONG ...]` — Explicit seed track(s)
- `--artist A [...]` — Artist radio: the artist and similar ones
- `--genre G [...]`, `--tag T [...]` — Tracks of YouTube Music playlists found for a genre, mood or theme
- Several seeds alternate in the result. Printing does not take the library lock.
- `--save [NAME]` — Save into a new playlist (default `Recommendation`, auto-suffixed `(2)`, `(3)`... to avoid collisions)
- `--overwrite` — Overwrite `--save` target instead of suffixing
- `--daily` — Downloads `[recommend] daily_size` songs (or `--size`) into `<Weekday> Recommendation`, in place of last week's (`undo` brings that back). The weekday is always English. The seeds are others than the last time, and songs recommended in the last 7 days are left out. `daily.json` keeps when each was made, the seeds, the reason and the songs; a playlist without an entry is of the last such weekday on or before the date of its file. If YouTube Music answers for no seed, the error says so; "no new songs" means that it answered. If you rename one, it is yours. `[recommend] daily_keep` below 7 deletes the oldest ones (`undo` works). Returns also `"daily": {"name", "weekday", "made_on", "today", "seeds", "reason", "tracks"}`. No song to start from, no new songs, or none downloaded: exit `1`.
- `--daily --if-due` — nothing if today's is there or was kept, or if `[recommend] daily_days` leaves today out; two runs at once download once
- **Where to start** when nothing is asked for (`services/seeds.py`; the same for `recommend`, `--from-history`, `--refresh-cache` and `--daily`): there are 5 starts. Without plays, they are taken from `[recommend] genres` and `artists`. For each 8 different songs that were played, begun ones counted, one start is a song that is played a lot instead; from 33 songs on, all are. Without plays and without those lists, songs of the playlists are taken. Without anything, nothing is asked, and the error has the action `choose_taste` (exit `1`). `reason` says it: “Because you like Jazz, and play Juno Reed a lot”.
- `[recommend] daily_from` is a list of `most played`, `playlist:NAME`, `artist:NAME` and `genre:NAME`. A playlist that is gone is left out with a warning.
- **Songs of a day:** with `[recommend] daily_after = "delete"` (default `keep`: nothing is ever deleted) the songs of a daily playlist go when it goes. That is at two moments: when there are more than `daily_keep`, and when its weekday is made again a week later, after the new songs were downloaded.
  - Only files that the run of that day downloaded itself can go, and only of days made while `delete` was set; `recommend days --include-earlier` includes those that are there. Days made before Tarab noted the files are never touched.
  - A song stays when another playlist or a pin of a deleted one has it (liked songs are a playlist), when the new list has it, when it plays or waits in a player, when a double was merged into it, when the day was kept, when the user added it to the library again without a playlist (`library add`, `import FILE`; it is never deleted then), and when `daily_spare` names a reason: `liked`, or `played` (any play that counts, see `watch`). Whatever cannot be known keeps it: a player other than mpv that is running, no session bus, plays or playlists that cannot be read. Without a single play of any song while the day was there, nobody counted (`timer enable watch` does), so its songs without a play stay too. Such songs are `undecided` in `daily.json`: `prune_orphans` leaves them, and each daily run looks at them again. Whether somebody counted is asked of the time while the day was there, so counting that begins later deletes nothing.
  - They go to `trash/<time>/` with their lyrics, and `undo NAME` brings them back with the playlist, also `undo NAME --to VERSION`. What came back never goes again. After `daily_trash_days` (30) the next daily run deletes them for good, as long as `delete` is set.
  - The result has `"removed": [{"playlist", "songs", "stays": {file: reason}, "batch"}]` and `"emptied": [file]`. `--dry-run` shows the same. The activity log has every name.
  - `daily.json` names the songs that stayed. If it cannot be read, nothing goes, it is not written over, and `prune_orphans` deletes nothing.
- `recommend keep [DAY] [--as NAME]` — makes a daily playlist (a weekday, default: the newest) an ordinary one called NAME (default `Recommendations <date>`), and its songs stay: `{"from", "playlist", "tracks"}`. `undo NAME` gives it its old name again; its songs stay all the same.
- `recommend days` — `{"due", "mode" (`[recommend] daily`: what the window does when it is due), "size", "days": [as "daily", newest first], "goes_on": {playlist: date}, "saved", "last_run": entry of the activity log or null}`. `goes_on` has the days whose songs can go, and when that is if one is made on each chosen day; `saved`: today's was made an ordinary playlist
- `recommend days --include-earlier` — the days that are there now go with their songs like new ones (needs `daily_after = "delete"`): `{"included", "unknown"}`, names of playlists; of the `unknown` ones nobody noted what was downloaded, so their songs stay
- `--refresh-cache` — finds others than those of the last search, for `tarab home`; only prints, so not with `--save`, `-p` or `--daily`
- `recommend last` — the songs of the last search, without those dismissed since. Songs are `{"artist", "title", "video_id", "url", "seed", "duration", "album", "thumbnail", "file" (if the library has it), "cover" (a picture on this computer)}`, unknown values `null`; the search returns them in the same form with `"seeds"`.
- `recommend dismiss URL...`, `recommend restore URL...` — leave songs out from now on, also in other videos of the same name; and the reverse
- `-p, --playlist DEST [...]` + `--at POS` — Add directly into existing playlist(s)
- `--no-dupes` / `--force` / `--move`, `--include-known`, `--no-pin`, `--no-refresh`

#### `tarab merge`
Add all tracks from source playlist(s) into target playlist(s).
- Positional: `sources...`
- `-p, --playlist, --into DEST [...]` — Target playlist(s)
- `--at POS`, `--no-dupes` / `--force` / `--move`, `--no-pin`, `--no-refresh`

#### `tarab dedupe`
Remove duplicate tracks from playlist(s).
- Positional: `playlists...`
- `--keep first|last` (default: `first`), `--no-refresh`

#### `tarab duplicates [--merge]`
Find the same song stored in several audio files, and merge them. Without `--merge` (or with `--dry-run`) nothing changes.
- **Match:** same primary artist and title without download noise (tags and filename), at most 3 s apart, and the same version words: live, remix, acoustic, slowed... never merge with the plain song. If `fpcalc` (Chromaprint) is installed, the sound must match too; pairs that only look alike are listed and left alone (`different_audio`). `by_sound` says whether the sound was compared.
- **Kept file:** lossless first, then bitrate (Opus, AAC and Vorbis count for more than MP3), then the most complete tags.
- **Merge:** playlists (undoable), link folders, pins, `tracks_index.json`, YouTube Music ids and lyrics offsets point to the kept file. It also gets the other file's `.lrc`/`.words.lrc` if it has none, unless its lyrics were removed by hand. Then the other files move to `<state_dir>/trash/<time>/`. Nothing is deleted.
- `--no-refresh` skips reloading players.
- `merged_files.json` remembers the old names, so `sync`, `add`, `import`, `recommend`, play counts and `undo` use the kept file. To get a file back, move it from the trash to `Tracks/`.
- Pipelines: `"list Liked | duplicates"` selects, `"list Liked | duplicates --merge"` merges. Only files in the input are compared.

#### `tarab slice` (alias: `subplaylist`)
Create a sub-playlist from an existing playlist.
- Positional: `source`, `[dest]` (or `-o / --out / --into NAME`)
- `--range A:B` — 1-based slice (e.g. `1:50`)
- `--random N` — Random sample of `N` tracks
- A playlist with the new name is replaced (`tarab undo` brings it back). When no track fits, nothing changes and the exit code is `2`.
- `--artist TEXT` — Filter by artist substring
- `--match TEXT` — Filter by title/filename substring
- `--exclude PL [PL ...]` — Set-difference (exclude tracks in other playlists, which must exist)
- `--sort artist|title|duration`, `--reverse`: the order of `playlist sort`
- `--no-pin`, `--no-refresh`

#### `tarab shuffle`
Shuffle a playlist in-place or into a new/existing destination playlist.
- Positional: `playlist`
- `-o, --out, --into DEST` — Destination playlist (created if missing; default: in-place)
- `--no-refresh`

#### `tarab playlist create|rename|delete|move|drop|sort|pin|unpin|cover`
Manage whole playlists, and edit one by position. Each command takes one snapshot per playlist, so `undo` reverts it. `--no-refresh` skips reloading players.
- `create NAME`: an empty playlist. `rename OLD NEW`: a new name that is taken (in any case) is refused with exit `2`, nothing is overwritten; changing only the case works. Unsafe characters become `_`; a name may have 200 bytes.
- `delete NAME...`: nothing is deleted unless all exist. `undo NAME` restores tracks and pins. In the folder of a playlist only links to songs are ever deleted, here and in every other change. A file of your own, or a link that has become the last copy of its song, stays, and `delete` names it.
- `move NAME POSITION... --to POS`: the tracks keep their order and the first one ends up at `POS` (`start`, `end`, 1-based or negative, as in `add --at`). A smart playlist and one of `recommend --daily` are refused (exit `2`), as with `--into`. `drop NAME POSITION...` removes exactly these entries, also one of several identical ones; a file is unpinned when no entry of it remains. Positions are those of `list NAME`; a wrong one changes nothing.
- `move NAME POSITION... --into=PLAYLIST [--at POS]` moves the entries to another playlist, which is made if it is not there. They go to where `add` puts songs, or to `POS`, as in `add --at`. A song that it has already, or that is moved twice, is there once and leaves NAME all the same. Added songs are pinned, as with `add`. PLAYLIST is written first, so a crash leaves songs in both and never in none; the same command then does the rest. A smart playlist, one of `recommend --daily` and NAME itself are refused (exit `2`). `changed` names the playlists that are different now: `undo` with these names takes it back.
- `sort NAME KEY [--reverse]` puts it in an order of `list --sort` for good; entries whose file is gone go last.
- `pin NAME...` keeps playlists at the top of the list in the window, `unpin NAME...` no longer; no track changes, so `undo` has nothing to do. Nothing changes unless all exist. The names are in `favourites.json` in the state directory; they follow `rename` and go with `delete`. Pinned *tracks* are something else (`unpin PLAYLIST FILE`).
- `cover NAME... --image FILE` gives playlists of any kind a picture of their own, `--no-image` the covers of their songs again: `[{"playlist", "cover": absolute path | null}]`. FILE is a JPEG, PNG or WebP (judged by its first bytes) of at most 20 MiB; anything else changes nothing (exit `2`). One with more than 4096 pixels a side, or a JPEG that EXIF says is stored turned or mirrored, is kept as an upright copy of at most 1024 pixels a side, which `ffmpeg` makes; without `ffmpeg` it is refused with the action `install_programs`. Any other picture is kept as it is. Nothing changes unless all playlists exist.
  - A copy is kept in `<state_dir>/playlist_covers/`, named by its content, and `playlist_covers.json` says which playlist has which. When the copy is gone, the covers of the songs are shown. Copies that no playlist and no `undo` needs are deleted at the next choice.
  - It is only on this computer: no service, `.m3u8` file or player gets it. A sync, a rule or the recommendations of a day fill the playlist without touching it. It follows `rename`, goes with `delete` and comes back with the `undo` of that; to choose one is nothing that `undo` takes back. `backup` has it.
  - Everything that shows a playlist asks `core/playlist_covers.py`: `list`, `home`, `search --group`, `wrapped`, and the phone (`getCoverArt`, with another id for each picture, since apps keep what they got).
- `--json`: `{"playlist"}`, `{"playlist", "from"}`, `{"deleted": [name]}`, `{"playlist", "moved": [file]}`, `{"playlist", "into", "moved": [file], "changed": [name]}` with `--into`, `{"playlist", "removed": [file]}`, `{"playlist", "sorted": key}`, `{"playlists": [name]}` for `pin` and `unpin`.
- **Rename** moves the index file, link folder, pins, undo history, copies in local players, and the link to the copy on a service (which keeps its title there, and is updated by later pushes and pulls).
- **Synced playlists:** a source knows a playlist only by its name. A renamed one becomes your own: no sync changes or removes it, and the next sync creates the old name again. Rename it on the service too, and sync continues with the renamed one and its pins. A deleted one comes back at the next sync. Pins recorded for moved tracks follow them; the source's own tracks return to the source's order. Each case is warned about.
- **Services:** nothing is deleted or renamed there. `create` does not refresh players, because a push would empty a playlist of that name on a service; players that import playlists (`cliamp`) show it after the first `add`.
- **Config:** it is never edited. A warning names the keys that still use the old name (`[sinks.X] playlists`, `[smart."X"]`); a smart playlist that was renamed or deleted comes back at its next rebuild.

#### `tarab diff`
Compare two playlists (`Shared`, `Only in first`, `Only in second`), or one playlist with its copy on a service: `diff NAME --remote SERVICE` (read-only).

#### `tarab pull SERVICE [PLAYLIST...] [--remove] [--no-refresh]`
Merge edits made on `ytmusic`, `subsonic` or `jellyfin` into local playlists (default: every playlist pushed or pulled before).
- Three-way: local, remote, and the base state (tracks *seen* in the remote playlist after the last push or pull; a push reads the playlist back).
- Remote only and not in the base: downloaded if missing (the exact video on YouTube Music), appended and pinned. In the base but no longer here: removed locally, not added again. In the base but no longer remote: removed remotely, dropped only with `--remove`. Local only and not in the base: never matched or new, always kept.
- Removals are withheld (exit `1`) when they are not proven: the last push did not finish, or the remote has more unreadable entries than at the last push or pull.
- Every playlist is read completely before anything changes; a missing or incomplete one aborts the command. YouTube Music counts hidden videos it does not list: the list is accepted when a second read is identical.
- The local playlist is written once, so one `undo` reverts it. Other enabled sinks are refreshed, the pulled service is not.
- Order is not compared; repeated tracks count once.

#### `tarab stats [SECTION...]`
Show `Tracks/` count & size, playlist counts, and top played tracks/artists. `--source all|cliamp|mpris|phone|imported|listenbrainz|lastfm` (default `[history] source`, else `all`), `--top N` entries in the lists (default 10).
Sections replace the overview (`all` = overview and every section); in `--json` each adds one key to the overview's keys:
- `forgotten`: library tracks with at least 3 plays and none in the last 180 days (`stats forgotten --json | tarab add -p NAME` works).
- `genres`, `decades`: tracks and plays per genre (a track counts for its first genre) and release decade.
- `trends`: plays, favourite artist and genre in each of the last 12 months. `streaks`: current and longest run of days with a play. Both use the local time zone.
- `coverage`: share of tracks with synced lyrics, any lyrics, genre, year and cover art; formats with average bitrate; bitrate steps.
- Tags come from the tag cache and lyrics from the search index, so only the first run reads every file. The filter fields `synced` and `bitrate` find the tracks behind the numbers.

#### `tarab history`
Recent plays from any provider (`--source`, `-l/--limit`). `played_at` in `--json` is local time with its offset; `file` is the song in `Tracks/`, or `null`. So it is in `top_tracks` of `stats`. `heard` is the time listened in seconds (`null`: unknown), `estimated` whether it was not measured, `source` what it was started from (such as `playlist:Gym`, or `null`).
- **`all`**, the default, has the plays of every local provider, oldest first. Two providers that have one song (same title, an artist in common) begin within 2 minutes have the same listen: it is there once, with what each of them knows.
- Where the time heard is unknown, it is the time until the next play, at most the length of the song; without a length it stays unknown. cliamp notes a song when it starts: under 30 seconds is a skip and left out of `all`.
- **`cliamp`** lists each file once, with its last time, and at most 200. `watch` (at its start and after every play), `serve` (every 2 minutes), `recommend --daily` and every command that reads these plays copy the new ones to `<state_dir>/plays-cliamp.jsonl`, under `plays.lock`. Nothing is ever deleted there, whatever happens to the list of cliamp.
- `scrobble` sends only what cliamp itself still lists, and refuses `all` and `imported`: plays that were only copied or imported are never sent.
- **`phone`** has the plays that an app told the server for the phone, in `<state_dir>/plays-phone.jsonl`. A play of the same song that began less than half of its length away (at least 30 seconds) is the same one, told twice.
- `history import FILE...` reads the "Extended streaming history" of Spotify (ZIP or JSON) into `<state_dir>/plays-imported.jsonl`: songs heard for at least 30 seconds, each once, also after a second import. Only time, title, artist and album are taken from the files. One file that cannot be read stops the import before anything is written. `--json`: `{"plays", "added", "first", "last"}`; `-n` writes nothing.

#### `tarab setup [--programs | --install PROGRAM...] [--folder F] [--look F] [--add F [--how copy|move|link]] [--count-plays on|off] [--daily on|off] [--recommendations on|off] [--genres NAME...] [--artists NAME...] [--find-artist NAME]`
The first questions. In a terminal without options it asks them; with `--json` or options it does what they say and prints the state ([docs/GUIDE.md](docs/GUIDE.md#the-setup-for-programs)).
- `PROGRAMS` and `CHOICES` (`services/setup.py`) are what it offers. The choices are the timer `watch`, `recommend.daily` (`auto` or `off`) and `recommend.suggestions`; none is on before the user says so.
- `--genres` and `--artists` replace `[recommend] genres` and `artists` (`services/taste.py`); an option without a name empties its list. Nothing is sent for that. `taste` has them, with `known_genres` and `known_artists` to choose from: those of the library first, by the number of songs.
- `--find-artist` is the only option that sends something: YouTube Music is told the name, and `found_artists` has up to 6 names (else `null`).
- `--programs` only tells which programs are there: a line each, with name, state and text, and tabs between them. The state is `installed`, `needed` or `impossible` (only the user can install it here). `--install` installs those that are missing (`services/installing.py`), with the first package manager that is there and asks for no password (`UNATTENDED`: winget, brew, uv, pipx), and prints `NAME: installed.` or why not (exit `1`). A way with `sudo` is only named. The page of the Windows installer (`packaging/windows/programs.pas`) shows these lines and has no list of its own.
- **A program is offered where it is missing**: who needs one raises `ProgramMissingError` with its name, and the envelope has that as `meta.needs`. It means that the same command can run again as it is once the program is there, and does nothing twice. So `batch` and `import` say it only where a second run skips what is there, and a `query` that does several things never does. In a terminal Tarab asks, installs, and runs the command again (`commands/offering.py`); the GUI does the same (`state/waiting.rs`). A timer, a pipe, a dry run and `--json` are never asked. The activity log has one entry for both runs.
- It writes the config file in use, also one in the old place. A library whose folder is missing is never made anew (exit `1`).

#### `tarab library [show]`, `use FOLDER`, `move FOLDER | --give-up`, `add FOLDER [--copy | --move | --link]`, `keep`, `empty-trash`
The folders of the library, and what the trash takes: `"trash": {"folder", "songs", "size", "same_disk"}`. A library folder has `Tracks/` and `Playlists/`. `library` followed by a clause, a filter or `|` is the stage of that name.
- `use` takes a folder that has `Tracks/`, or an empty one, outside of the songs, playlists and state folders (exit `2` otherwise). Nothing is moved.
- `move`: `<state_dir>/library_move.json` (the plan) is written first, then each file gets its copy under a temporary name, is read back, compared, renamed, and noted in `library_move.jsonl` with size, time and inode of the original. On one drive a hard link takes the place of the copy. When a whole pass finds nothing new or changed, the config is replaced in one step; then playlists are exported to the players, the last list is changed, and the old files go.
- Only files with a line in `library_move.jsonl` that still have the noted size, time and inode are deleted, and links in playlist folders that lead to them. `left` names the rest. A copy must be there and not be empty at that moment. A file that another program has open is named in `notes`; the plan stays, and the same command deletes it later.
- Every step can be repeated: the same command goes on. Another target is refused until then; `--give-up` forgets the plan.
- Refused before anything is written: too little space (100 MB must stay free), missing rights, a folder that has `Tracks/` or `Playlists/` already. Names that the new drive does not take are refused before the plan.
- `add` searches the folders inside, without hidden ones. Names are `Artist - Title` from the tags, else the file name; a different file with the same name gets " (2)". Songs that the library has by artist and title, or byte for byte, are left out. `--move` deletes the files at the end, after the new names are on the drive, and only those whose copy was compared; exit `1` if a file failed.
- `keep` goes on with an empty folder that was taken for the place of a missing disk.
- `empty-trash` deletes for good what is in the trash, and only what its `contents.json` lists. It is never done by itself; a terminal asks first. `{"songs", "size", "failed": [folder]}`, exit `1` when a folder could not be emptied.
- A full disk ends a command with `The disk is full: PATH cannot be written.` and the `action` `full_disk`, or only `The disk is full.` when yt-dlp or spotDL say so.

#### `tarab wrapped [YEAR]`
Your year in music, from `[history] source`: the calendar year in local time, by default this one. Nothing is asked or sent; it works on any day.
- The chapters are functions in `CHAPTERS` (`services/wrapped/`): `time`, `first`, `songs`, `artists`, `albums`, `genres`, `playlists`, `discoveries`, `loyal`, `day`, `repeat`, `clock`, `streak`, `months`, `decades`. One with too little to tell is left out. `--only artists,clock` makes only these.
- Songs and artists are ranked by plays, then by time; every artist of a song counts. Names, albums, genres and years come from the tags of the library, for other songs from the play.
- `time` is compared with the same part of the year before, and only if that was all recorded. `discoveries` and `loyal` need an earlier year with plays. More than 30 days without any play are a gap in the record: they are no silence of an artist, and plays after one are "known since" that day.
- `repeat` says "at least" when cliamp was used that day, as it lists each song only once.
- `--save` puts the 100 most played songs, as far as the library has them, into the playlist `Top Songs YEAR` and pins them. Again, it replaces them; `undo` goes back. `--no-refresh` as elsewhere. Without such songs it fails (exit `1`).
- `--json` is described in [docs/GUIDE.md](docs/GUIDE.md#your-year-in-music).

#### `tarab artists`, `albums`, `artist NAME`, `album NAME [--artist A]`
The library by who made it. `artists` and `albums` list all, sorted by `--sort name|tracks|duration|plays|last_played|added` (`albums` also `artist`, `year`; default `name`), `--reverse` the other way round.
- In `--json` each has `{"name", "tracks", "duration", "plays", "last_played", "added", "file"}`, artists also the number of `albums`, albums `artist` and `year`. `file` is the song whose cover stands for it. `artist` and `album` add `songs`, `playlists` (names), and for an artist `albums` (a list) and `most_played` (at most 5).
- Names are compared without case, accents and extra spaces, as a whole: `artist Ann` is not Anna. The filter `artist:ann` finds a part of a name.
- A song counts for each artist its tag names: several values, or one with "/". "A & B" and "A feat. B" are one name, as nothing tells a band from two artists. Of "A, B" each part finds the song too, as `stats` counts plays for each part.
- An album is its title and its album artist (the tag `albumartist`, else the first artist), so a compilation stays together. Two albums with one title are two; `album` then needs `--artist` and names the choices (exit `2`). Songs without an album are in none.
- The stages `artist NAME` and `album NAME [--artist A]` are sources with the same songs: `artist "Juno Reed" | play --shuffle`.

#### `tarab scrobble [listenbrainz] [lastfm]`
Submit new cliamp plays (≥ 30 s) to the named or every configured target; `--from SOURCE` reads another local history than that of cliamp. Each target keeps a cursor in `scrobble_state.json`; a failed submission keeps its plays queued for the next run (exit `1`). `contrib/systemd/tarab-scrobble.timer` runs it every 30 minutes. Credentials: secret `listenbrainz.token`; Last.fm `lastfm.api_key` + `lastfm.api_secret` and `tarab auth lastfm` (then `--finish`).

#### `tarab watch [listenbrainz] [lastfm] [--smart] [--wait]`
Scrobble live, until SIGTERM or Ctrl+C. Needs `busctl` (systemd) and the session bus.
- Follows the MPRIS players in `[watch] players` (default: `mpv`, `cliamp`, `vlc`, `audacious`; mpv needs the mpv-mpris plugin, except one that Tarab started). Browsers are left out because they also report videos. Signals only wake it; the state of every player is then read in full.
- A play counts after half the track or 4 minutes of listening. Pauses and skipped parts do not count, tracks under 30 s never do, a track on repeat counts again. Files without an artist tag count only when they are in `Tracks/`.
- Counted plays are appended to `<state_dir>/plays.jsonl`, readable as history provider `mpris` (`history --source mpris`, `[history] source`), then submitted. Its cursors in `scrobble_state.json` are named `mpris:<target>` and follow the order of recording, because plays of two players can overlap.
- What was started and how long it was heard is in `<state_dir>/plays-details.jsonl`, since an older Tarab drops lines of `plays.jsonl` with unknown fields. The source is that of the last list, if Tarab started the player and the song was not added by hand. The time is written when the song ends or `watch` stops; pauses do not count.
- A play in cliamp is not recorded: it makes `watch` submit cliamp's own history through the cursors `scrobble` uses, so the timer may stay enabled. `scrobble.lock` keeps the two apart.
- "Now playing" is sent after 3 s. Failed submissions stay queued on disk and are retried after 1 to 30 minutes, at the next play, and at the next start. `tarab scrobble --from mpris` sends them by hand.
- `--smart` rebuilds smart playlists after every play. With `--dry-run` it only logs. A second watcher exits with `3`; with `--wait` it takes over when the first one ends. `tarab timer enable watch` runs it as a service.

#### `tarab remove` (alias: `rm`)
Remove a track by 1-based index or substring match. A number above the length of the playlist is a text, such as the title `1979`; `0` matches nothing.
- Supports `tarab remove "<target>" -p <pl1> <pl2>...` or `tarab remove <playlist> <target>`.
- `... | tarab remove -p <pl>` removes the tracks read from stdin.
- When one of the playlists does not exist, nothing is removed (exit `2`).
- `-p, --playlist NAME [...]`, `--no-refresh`

#### `tarab list` (alias: `ls`)
List all playlists (with pinned counts) or numbered tracks inside a playlist. `-w/--where FILTER` lists matching tracks of the playlist or library; so do filter fields as options (`--genre pop --plays 0`). In `--json`, `index` is the 1-based position in the playlist, also when filtered or sorted; for the library and in pipelines it only numbers the result.
- `--sort KEY [--reverse]`: `added`, `album` (then disc and number), `artist` (then album and title), `duration`, `genre`, `last_played`, `plays`, `title`, `year`. `added`, `plays` and `last_played` begin with the highest. Text is compared without case, accents and a leading "The". Songs without the value come last in both directions, equal ones keep the order of the list. Without a playlist it sorts the library. The `sort` stage, smart playlists and `playlist sort` use the same orders (`smart/sorting.py`).
- `--names` prints only the names of the playlists, one per line, for scripts; `--sort`, `--reverse` and `--kind` go with it.
- `--with plays` reads the history for `plays` and `last_played`, which are `null` otherwise.
- `list` without a playlist and options, and `--playlists`, list playlists. In `--json` each has `name`, `tracks`, `pinned`, `favourite` (`playlist pin` keeps it at the top), `duration` (seconds; `untimed` is the number of entries whose length is not known), `artists` (different ones), `missing` (entries whose file is gone), `updated` and `created` (seconds since 1970; the latter as far as snapshots and pins tell), `kind` (`own`, `smart`: a rule fills it, `daily`: recommendations for one `day`, `followed`: a sync copies it from `source`), `rule` (the name of the rule that fills a smart one), `cover` (the absolute path of the picture that the user chose for it, else `null`), `front` (the first files, whose covers stand for it when `cover` is `null`), `plays` and `last_played` (of all its songs) and `sort_name` (the name as it is compared).
- `--playlists --sort KEY [--reverse]`: `name`, `tracks`, `duration`, `plays`, `last_played`, `updated`, `created`, `artists`. All but `name` and `duration` begin with the highest; what is not known comes last. `--kind KIND` lists only those. `--playlists` is needed because `--sort` and `--with` alone are about songs. The numbers are made in one place, `core/playlist_info.py`.
- With a filter, `--sort` or `--with`, and in pipelines, `--json` rows also have `artist`, `title`, `url`, `album`, `genre`, `year`, `added` and `last_played` (seconds since 1970), `plays`, and `sort`: the texts, disc and track number that are compared. What is not known is `""` or `null`. The plain list of a playlist reads no tags, and is the only one that has entries whose file is gone.

#### `tarab query "PROGRAM"` (alias: `q`; also `tarab "PROGRAM"`)
Runs a program in the language below. `--explain` prints the checked tree (with `--json` as data) and runs nothing; `--words` takes every argument as one word; `--no-refresh` applies to all statements. Without text: lists stages, clauses and filter fields. `query 'STAGE --help'` shows one stage.

##### The language
`text → lexer → parser → syntax tree → checker → plan → evaluator` (`language/`, then `query/`). The parser names no stage, clause, field or command: what it must know about a name comes from its registry entry (`takes_filter`, `takes_clauses`, `clause`).

```ebnf
program   = pipeline { ";" pipeline } [ ";" ] ;
pipeline  = call { "|" call } ;
call      = NAME body { CLAUSE body }                (* clauses: only after a stage with takes_clauses *)
          | CLAUSE body ;                            (* after "|", a clause of two words *)
body      = [ filter ]                               (* a stage or clause with takes_filter *)
          | TEXT                                     (* a stage with configure=None: up to "|", ";" or ")" *)
          | { WORD } [ "(" pipeline ")" ] ;          (* every other stage, clause or command *)
filter    = both { "OR" both } ;
both      = negated { [ "AND" ] negated } ;
negated   = "NOT" negated | "(" filter ")" | FIELD OP VALUE | VALUE ;
OP        = ":" | "=" | "!=" | "~" | "<" | "<=" | ">" | ">=" ;
```

- **Words** follow the quoting of a shell: `"My Mix"`, `'b(c'`, `\|`. An apostrophe inside a word is text (`Don't`). `|`, `(` and `)` always separate; `;` only at the end of a word, so `Steins;Gate` is one word.
- **Filter values** are text up to the next space or parenthesis, or quoted at the start. Nothing is escaped there, so a regular expression is written as it is. In parentheses, and in `--where`, `|` and `;` are ordinary characters. `AND`, `OR`, `NOT` and clause words are accepted in any case.
- **Pipelines** pass tracks on: a `source` starts one, a `filter` or `action` needs tracks, `either` may do both. `add into Liked (recommend --genre rap)` means `recommend --genre rap | add Liked`. Actions pass their tracks on and lock the library only while writing.
- **Clauses** are stages called without `|`, from left to right: `where FILTER`, `order by KEY [asc|desc]` or `sort by ...` (the stage `sort`), `limit N`. They may follow `from`, `library` and `history`. Those of two words also name their stage after `|`: `list | sort by title`. A quoted word is never a clause word: `from "limit" limit 5`. `list`, `search` and the other older sources take such words as names, as they always did.
- **`list --repeats PLAYLIST...`** keeps songs that are there several times; else `list` and `from` hold each once.
- **`files FILE...`** has these songs of the library in the order given, also one several times: `files "B.mp3" "A.mp3" | add Gym`. One that the library does not have: exit `2`.
- **`from PLAYLIST...`** is `list` with clauses; `from library` is the whole library (`from "library"` is a playlist of that name).
- **Statements:** every command is one, without its global options (`sync spotify ; from library where added<7 | add New`). A name that is both (`list`, `add`...) and stands alone is the stage if that can start a pipeline and accepts the arguments, else the command. Statements run in order and stop at the first exit code other than 0, which becomes the result. Each takes the library lock for itself. With one pipeline `--json` has its `{"tracks", "actions"}` as `data`; otherwise `data` is `{"statements": [{"statement", "exit_code", "data"}]}` with those that finished.
- **Field options:** every filter field is an option of every source and of `tarab list`: `list OldMix --genre pop --plays 0`. All must match, as with `field:VALUE`. They select from what the source returns (`history --limit 20 --genre pop`: from the last 20). An option that the stage has itself, also abbreviated, wins: `recommend --genre rap` asks for rap.
- **Checked before anything runs**, in all statements: names, options, values, filters, the order of stages, and in `serve` what needs a terminal. Errors show the line with a caret and the nearest known name (exit `2`). Playlists are looked up while running, because an earlier statement may create them (in a dry run it does not), and so is what only a command itself can judge, unless it has a `check` (`CommandSpec`).
- **Without quoting the whole text:** `tarab from "My Mix" where genre:rap limit 5`. This applies if the first word is a stage but not a command; such lines were errors before, so no other line changed its meaning. Every argument is one word, whatever it contains; `'|'`, `';'`, `'('` and `')'` as arguments of their own separate. After `where`, arguments are filter text as after `--where`. The options of `query` and the global ones may stand anywhere before `--`. `tarab query A B` still joins its arguments with spaces.

Filters are shared by `where`, `list --where`, `browse --where` and the smart-playlist key `where`; fields come from the `FIELDS` registry (`language/expr.py`).

Any command that prints tracks (human text or `--json`) can be piped into `tarab add -p NAME` or `tarab remove -p NAME`. Tracks are matched to library files by file, label, then artist and title; `add` downloads the rest.

#### `tarab search WORDS`, `show TRACK`, `browse [PLAYLIST...]`
`search` uses an SQLite FTS5 index (`<state_dir>/search.db`, a disposable cache updated by file mtime) over title, artist, album, genre and lyrics; accents and Arabic vowel marks are ignored, as is the difference between the forms of alef, between ى and ي, and between ة and ه. Every word must be there, in any order, the last one also as the beginning of a word; of Chinese and Japanese, each character is a word, and those written together have to be together. The one ranking is in `services/finding.py`: a song that is called exactly so comes first, then those that begin with the words, then the others by BM25; songs that have some of the words only in their lyrics come last.
- Only when nothing is found, each unknown word is replaced by the nearest one of the index (`core/spelling.py`: at least 3 letters, no digits, the same first or second letter, at most 2 letters more or less, similarity 0.75). The words that were searched for instead are `corrected` in `meta`; people read `No results for "ketle". Showing "kettle".` on stderr.
- Rows are those of `list` with `line`, the lyric line that has the words ("" if none), and `marks`, where they are in it (`[[first, end], ...]` in characters). `meta.total` counts all results, also those beyond `--limit` (default 20). Exit `1` when nothing is found.
- `--group` shows results by kind, the kind with the best result first: `[{"kind": "songs"|"artists"|"albums"|"playlists"|"lyrics", "total", "items"}]`, at most `--limit` of each. Items of the kinds `songs` and `lyrics` (found only there) are rows as above, the others `{"name", "artist" (of an album), "year" (of an album), "tracks", "file" (a song whose cover stands for it)}`; playlists also have `cover`, as in `list`.
- `--in PLAYLIST` and `--where FILTER` leave only songs of a playlist, or that pass a filter; `--group` then has only songs and lyrics. The stage `search` takes `--in` too.

`show` prints one track's tags, plays, playlists and lyrics; with `--json` also `timed`: the lyric lines as `{"start", "end", "text", "words": [{"start", "text"}]}` in seconds (`words` is empty when only the lines are timed). `--lines N` prints at most so many lines of lyrics (`0`: all). `browse` picks tracks in fzf with `show` as preview and prints them.

#### `tarab cover FILE...`
The embedded cover art of tracks as image files: `[{"file", "cover": absolute path | null}]` in the order given. FILE is a file name in `Tracks/` (a path is refused with exit `2`; write `--` before names, because one may begin with `-`). `null`: no such track, or no picture in it.
- The picture is copied as it is, the front cover if there are several. Only JPEG, PNG and WebP (judged by their first bytes) of at most 20 MiB count.
- Cache: `<state_dir>/covers/`, closed to other users. Each different picture is stored once, named by its SHA-256; `index.json` remembers the picture of each track by size and modification time, so known tracks are not opened. A picture that is replaced goes at once if no other track uses it. The rest is tidied once per process and when it is full (512 MiB): pictures no track uses go, and then the oldest ones, down to 90 %; ask again when a file is gone.

#### `tarab activity [--limit N]`
What Tarab did, from every place, newest first (default: 50): `[{"id", "at" (start, ISO 8601 with offset), "origin": "gui"|"terminal"|"timer"|"serve", "command", "title" (plain words), "seconds", "state": "running"|"done"|"failed"|"cancelled", "error", "action" (what helps, or ""), "summary", "kind": "change"|"task"|"playback", "removed": [{"playlist", "songs", "batch", "state"}], "missing": int, "args": [str]}]`; `error` and `summary` may be `null`. `removed` are songs that went with a playlist: `undo --batch` brings them back. `state` is worked out when it is read, here and in the `activity` event: `trash` (they can come back), `back` (at least one is in the library, and no more can come back), `gone` (deleted for good), or empty (not known, such as in a run of an older Tarab, whose `batch` is empty).
- **Recorded:** every run that changes, sends or downloads something, and logins (`--start`, `--finish` and `--logout` are one run each). Not recorded: what only reads, dry runs, playback that works (it is in the history), `player seek` and `volume`, `watch`, `serve`, `browse`, command lines with a mistake, and runs whose config cannot be loaded. A program is one run, named after the statements that change something. `title` is an order while it runs and when it failed (`Sync Spotify`), and says what was done afterwards (`Synced Spotify: 12 new songs`).
- **`args`** are the words of `command` one by one, to do it again: `command` is written for the shell of the system and is no use for that. The list is empty when a secret is among them, when they have more than 4000 characters or a name that is no text, and in rows of older versions.
- **Kind:** `task` is long work that can be done again as it is (sync, download, import, push, backup, tags), `playback` is `play` and `player`, `change` everything else. Entries of older versions get theirs from the title; their playback that worked is left out.
- **State:** `failed` is every exit code except `0` and `130`, so also a partial failure; `summary` then tells what was done. One exception: a `sync` or `pull` that ends with `1` only because songs are missing is `done`, and `missing` says how many (0 for every other run). These are the songs in `not_downloaded`, also those that a sync did not try again. A run that tried to download several songs and got none of them is `failed` whatever its exit code, since then the downloader does not work; songs that were not tried again do not count for that. A sync that got no list of songs from a service is `failed`, and so is a program that stopped before its last statement. What a new user meets (`error.type` `NothingYetError`: nothing was played yet) is `done`, with the text in `summary` and what helps in `action`. A run whose process was killed is `failed` too. Rows of older versions keep their state and have `missing` 0.
- **Origin:** `gui` for requests with the header `X-Tarab-Client: gui`, `serve` for other requests, `timer` for a process that systemd started without a terminal, else `terminal`.
- **Secrets:** the value of `auth --finish` (given or from stdin), passwords in URLs and options, and URL parameters such as `code`, `token` and `key` are replaced by `***`. Words of an error message that contain a part of such a value are, too.
- **File:** `<state_dir>/activity.jsonl`, mode 600, a line at the start and at the end of each run, written under `activity.lock`. Above 1 MiB it is cut to the last 500 runs, at most 512 KiB. Texts are cut at 500 characters. It is not in backups. If it cannot be written, the command runs anyway and warns.

#### `tarab serve [--host 127.0.0.1] [--port 8765] [--with-stdin]`
JSON-RPC 2.0 over HTTP for local clients, until SIGTERM or Ctrl+C.
- **`--with-stdin`** is for a program that starts its own server and keeps a pipe to its input: the server also stops when that closes, which the system does however the program ends. A change that runs is finished as with SIGTERM.
- **Connect:** read `<state_dir>/serve.json` (mode 600, removed on exit): `{"url", "token"}`. The token is new at every start. Send `POST /` with `Authorization: Bearer TOKEN` and `Content-Type: application/json`. Connections may be kept open. The header `X-Tarab-Client: gui` marks requests of the desktop app in `activity`.
- **Methods** (named parameters only; batches and notifications work):
  - `capabilities {}`: version, methods, commands, pipeline stages with usage, filter fields. `refused` lists what is not available here: `*` or `true` for everything, otherwise values of the `action` argument.
  - `query {"pipeline": str, "dry_run": bool = false, "refresh": bool = true}`: run a program (`query`), usually one pipeline.
  - `command {"args": [str, ...], "request": str = ""}`: run any command line without `tarab`, e.g. `["list", "Liked"]`. `request` is a name that the client makes up to cancel it by; two that run cannot have the same.
  - `cancel_request {"request": str}`: returns `{"request", "cancelled"}`. A `command` is cancelled only where it waits for a lock and holds none yet, so its change is made completely or not at all; only files that `import` or `add` copied from outside the library stay in it. One that takes no lock, such as `auth`, `timer` or `export`, is always finished. `cancelled: true` means that it was asked in time, `false` that its change has begun or that it has ended. What became of it is in the answer to the `command` itself: `JobCancelled` as below, or its result.
  - `start {"args": [str, ...], "title": str = ""}`: the same in the background; returns `{"job": int, "entry": str}` at once. `entry` is the `id` that the run gets in `activity`, if it is recorded there; `title` is what it is called there, in place of the one of the command. For a pipeline use `["query", "list Liked | tag gain"]`.
  - `cancel {"job": int}`: returns `{"job", "running"}`; `running: false` means it had already finished. An unknown job is error `-32602`.
  - `jobs {}`: running jobs and the last 20 finished ones, oldest first: `[{"job", "running", "progress": {"done", "total", "message"} | null, "envelope": {...} | null}]`. Arguments are not repeated, because they may hold a login.
  - `secret {"key": str, "value": str}` or `{"key": str, "clear": true}`: save or remove a key or password; returns its row (docs/GUIDE.md, "The secrets, for programs"). It is no job, and is in no event, log or `activity`. `command` and `start` refuse `config secret`.
- **Events:** `GET /events` with the same `Authorization` header answers with Server-Sent Events until either side closes. Each `data:` line is one JSON object; a line with only `:` comes every 15 s and means nothing. Apart from the player status, nothing is sent about the time before the request: connect first, then call `jobs`. Ignore unknown types.
  - `{"type": "progress", "job", "done", "total", "message"}`: whole numbers. `total` counts steps, or is 100 for downloads (then `done` is a percentage). One job may go through several rounds (downloads, then genres...).
  - `{"type": "log", "job", "level": "info"|"warning"|"error", "message"}`
  - `{"type": "finished", "job", "envelope"}`: the last event of a job.
  - `{"type": "reading", "done", "total"}`: a request has to read many files of the library first, as after the first start: how many it has read. It ends with the answer to the request. `serve` also begins to read by itself as soon as it can be reached: requests that need the songs wait for that, others do not.
  - `{"type": "library", "playlists": [names] | null}`: these playlists were written or deleted, by any program; `null`: tracks (at most every 5 s), pins of playlists, the config file with its smart playlists, or anything else changed. Playlists are compared once a second and tracks every 5 s, only while somebody listens.
  - `{"type": "player", ...}`: the fields of `player status`, once at the start and after every change of track, state, volume or a seek; not while the position just advances.
  - `{"type": "activity", "entry"}`: a run of any process started or ended; `entry` is a row of `activity`. A run that takes less than a second may only be reported once, when it has ended.
  - `{"type": "missed"}`: the client read too slowly (1000 events waited) and lost the events before this one; call `jobs` and load the library again.
- **Cancel** takes effect at the next progress report or wait for the library, and at once for a running downloader, ffmpeg, fpcalc, whisper or helper program, which is killed with everything it started. The envelope then has `error.type` `JobCancelled` and `exit_code` 130. What was finished stays (tagged files, downloaded tracks, playlists already written); a playlist or tag write is never cut short, and unfinished downloads are removed. Players may show the old state until the next change if their reload was cancelled. It does not act immediately during one web request (up to its timeout), one file copy, or while players reload. A job that has no such point left ends normally.
- **Results:** `query` and `command` return the `--json` envelope. A command that fails is still a JSON-RPC `result`, with `ok: false` and `error.exit_code` (`3`: library busy). A JSON-RPC `error` means a malformed request: `-32700`, `-32600`, `-32601`, `-32602`. What prints plain text has it in `data`: `list --names` a list, `export -o -`, `theme export -o -` and `completion` as `text`.
- **Refused transport requests:** (`POST` and `GET /events`) `401` wrong token, `403` an `Origin` header or a `Host` that is neither an IP address nor `localhost` (web pages, DNS rebinding), `411` no length, `413` more than 1 MiB, `415` other content type. No CORS headers are sent.
- **Refused commands:** those that need a terminal or never end (`browse`, `play`, `auth SERVICE` without `--start`, `--finish` or `--logout`, `lyrics live`, `config edit`, `watch`, `serve`), and the stages `browse` and `play`, in any statement, before anything runs. With `--background`, `play` is allowed as a command and as a stage.
- **Concurrency:** one thread per connection; writes take the library lock as in the CLI (`--lock-timeout` works in `args`). Jobs wait as long as another job of the same server uses the library, in no fixed order, and fail with exit code `3` only because of other programs. On exit jobs are cancelled, and a write started with `query` or `command` may finish for up to 30 s.
- **Warm data:** tags, lyrics index and playlist membership. Every request that uses them compares size, time and inode of the files in `Tracks/` and of the playlists, and reloads after a change. Plays are read again after 60 s. A changed config file is loaded at the next request. `--dry-run` applies to every request.
- The token allows everything the CLI can do. With another `--host`, it crosses the network unencrypted.

#### `tarab sync` (formerly the separate `spotify-sync` script)
Mirror remote playlists into the library. `spotify-sync [flags]` still works and equals
`tarab --lock-timeout 3600 sync spotify [flags]`.
- Positional: `SOURCE...` (default: every configured source; built in: `spotify`, `ytmusic`)
- `--playlist URL [...]`, `--include-liked`, `--auth`, `--status`
- Overrides: `--format`, `--bitrate`, `--link-mode`, `--no-delete`, `--prune-orphans`, `--playlist-numbering`
- `--no-refresh`: skip reloading players afterwards (by default every enabled sink refreshes the synced playlists)
- When the folder of the songs or of the playlists is gone (a disk that is not connected), it stops before it changes anything. A folder for playlists that was never there is made.
- Pins from `local_additions.json` are merged at their recorded position (`start`, `end`, 1-based or negative index).
- Playlists that are called the same on the service become `Name`, `Name (2)` and so on. Which address has which name is kept in `synced_playlists.json`, so a sync of only one of them, or another order, changes nothing. A name is free again when a whole sync no longer finds its playlist.
- `remove_deleted_playlists` only deletes playlists the source itself created earlier (tracked in `synced_playlists.json`); playlists made with Tarab are never removed. Nothing is removed after a partial fetch (`--playlist`, or a query that failed or found nothing), a playlist that exists but came back empty keeps its local copy, and `undo` restores a removed playlist.
- `--dry-run` fetches the lists and changes nothing, not even `sync.log`. It counts what the sync itself would do: a song that leaves its last playlist is among those that `prune_orphans` would delete.
- `prune_orphans` leaves alone what came into `Tracks/` while the sync ran. It keeps any track referenced by any playlist (including tarab-only playlists) or pinned in a deleted one, any that stayed when its daily playlist went (`daily.json`), and what a daily playlist that is still there downloaded. If `daily.json` cannot be read, it deletes nothing and says so.
- Logs to `<state_dir>/sync.log` (rotated at 5 MiB).
- A song that could not be downloaded is named with the reason and the command that adds another video as this song, also in the weeks when it is not tried (`<state_dir>/download_failures.json`; after three failures it is tried weekly). `reports[].not_downloaded` is `[{"song", "why", "url" (closest result, may be ""), "playlist", "command", "skipped" (not tried this time)}]`. `tarab doctor --only missing-songs` lists them at any time. A song leaves the list when it is in the library, or when no playlist of that source has it any more. A song without a link there (a file of the user, or gone) is in `not_downloaded` too, but not in `doctor`: it has no id.

#### `tarab players`
- `tarab players` lists every sink with on/off state; `tarab players sync [--only SINK...]` pushes all playlists to the enabled (or named) sinks. Exit `1` when a named one did not get them.
- Sinks: `cliamp`, `mpd`, `cmus`, `termusic` (checks `music_dirs`), `audacious` (opt-in; applied while Audacious is closed), `folder` (opt-in; `dir`, `format`, `absolute`), `device` (opt-in; `dir`, `playlists`, `transcode`; audio + relative `.m3u8`), `subsonic` and `jellyfin` (opt-in API push; credentials via secrets). See `tarab/config.example.toml`.
- `[sinks.device] transcode = "opus 128k"` (or `"mp3 320k"`) sends converted copies, made by ffmpeg with tags and cover kept (`transcode.py`). The library files never change. Exporting only writes the playlist; the refresh step converts the tracks of the refreshed playlists, on half of the CPU cores. A track is converted again only when its file or the profile changed (`<state_dir>/device/converted.json`). From the folder of the device only songs go that Tarab put there (that file, and `copied.json` beside it), or that the library has too, with the same name and size; all others stay. A file already in the target format at or below the target bitrate (10% tolerance for VBR) is used as it is. `A.mp3` and `A.flac` become `A (mp3).opus` and `A (flac).opus`. Files are converted under a temporary name that Syncthing ignores, then renamed.
- File sinks update on every playlist change; server sinks push once per command (refresh step).
- `subsonic`/`jellyfin` cache server ids per file; before each push, ids the server no longer has are searched again. Ids are sent 100 per request.
- `subsonic`/`jellyfin` are tested against fake HTTP servers only (no server installed here).

#### YouTube Music (`auth`, `sync ytmusic`, `push ytmusic`)
- `tarab auth ytmusic [--clipboard | --headers-file FILE]`: one-time browser-headers login (interactive paste when neither flag is given). It takes the request headers as Chrome, Edge and Firefox copy them, also "copy as cURL" and "copy as fetch (Node.js)", and keeps only those that make the login (`services/ytm_login.py`). YouTube is asked before anything is saved: a login that it refuses does not replace the one before; without an answer it is saved, not confirmed. Mode 600, `~/.config/tarab/ytmusic_auth.json`. (`tarab auth spotify` runs the spotDL OAuth.)
- Logins without a terminal, also through `serve`: `tarab auth SERVICE --start` returns `{"instructions"}`, plus `"url"` for Spotify and Last.fm; then `--finish [VALUE]`. Last.fm needs no value and returns `{"user"}`. Spotify takes the address the browser was sent to (`http://127.0.0.1:9900/?code=...`), YouTube Music the copied request headers; both return `{"ok": true}` and read stdin when VALUE is missing, which keeps it out of the process list. The values are never logged.
- `tarab auth status [--check]`: `[{"service": "spotify"|"ytmusic"|"lastfm", "state", "account", "detail", "action", "confirmed"}]`; `account` and `detail` may be `null`. `confirmed` is true only when the service has just accepted the login (with `--check`). `state` is `connected`, `expired` (a saved login that no longer works; `detail` says why), `disconnected`, or `unconfigured` (`detail` names what is missing: spotDL, API keys). Without `--check` only the saved files are read, so an ended YouTube Music login still counts as connected, and only Last.fm has a name. `--check` asks the services; when one cannot be reached, its state stays and `detail` says so. A sync, pull or push that fails with a saved login asks in the same way, and names an ended one with the `action` to log in. Secrets are never shown.
- `tarab auth SERVICE --logout`: deletes the saved login here (for Spotify the token of spotDL, which spotDL uses too) and returns `{"service", "state"}`. The service is not told: access can be withdrawn in the account settings there.
- `tarab sync ytmusic [--playlist ID|URL]`: mirror `[ytmusic] playlists` (`"library"` = your playlists, needs auth; public playlist ids/URLs need none). Without any, a sync that names `ytmusic` takes the library of who is logged in; one that names no source leaves YouTube Music out and says so. Uses the same engine as Spotify (index ids `ytm:<videoId>`, pins, links, sinks, known-failure log); downloads with yt-dlp.
- `tarab push ytmusic NAME...|--all [--privacy PRIVATE|UNLISTED|PUBLIC]`: create or replace playlists on the account. Exit `1` when some songs were left out. The privacy (default: private) is that of playlists that are new there. `--dry-run` compares with the copy there, which needs the login, and tells which songs only that one has: a push removes them.
  - The video of a song is, in this order: the address in its file (`purl` or comment, as yt-dlp and spotDL write it; only the address of one video counts), the id from a sync or pull, a search. The search asks without the login, and its first 10 results are checked (`core/same_song.py`): same title and artist, at most 5 seconds apart, and words such as live, remix or cover in both or in neither. If nothing fits, the song is left out and named.
  - `ytmusic_push.json` keeps the ids and where they are from; one without an origin is from an older version and is checked once. `video_addresses.json` keeps the addresses by name, size and time of the file; only files of the pushed playlist are read.
  - New songs are added before the old ones are removed. Then the playlist is read back: another id at the same place, or for a song of the same name, is that song. A video that YouTube refuses when it is added alone, shows greyed out, or counts without listing it is replaced once by a checked search, and not tried again for 30 days (`ytmusic_gone.json`). While YouTube still shows the old songs, or counts fewer than were sent, nothing is concluded: `confirmed` is `false`, and the next push or pull looks again. More than 5000 songs, old and new together, are refused before anything is changed (exit `1`). If YouTube takes none of the songs, or none has a video, the playlist stays as it was.
  - `--dry-run` also names the video of each song and where it is known from; it searches, but changes nothing there and no saved match.
- Sink `ytmusic` (opt-in) pushes changed playlists automatically. **Metrolist** (and other YouTube Music clients) show them after logging in with the same account.

#### `tarab smart [list|preview|refresh|save|delete|starters] [NAME...]`
- `list`: `[{"name", "built", "tracks", ...}]` with every setting of the rule, also those at their default. `built` tells whether the playlist exists, `tracks` how many it has (else `null`).
- `preview [NAME...]`: `{name: [label]}`; `preview --rule JSON` does it for a rule that is not saved, under the name `""`.
- `save NAME --rule JSON` creates or replaces a rule and returns it as `list` does. JSON is an object with the settings below (not `name`, `built` or `tracks`); a missing one gets its default. The rule is checked completely first (exit `2`). Only the settings that differ are written, as in `config set`; comments and other tables stay. The name is stored as a playlist name (`AC/DC` becomes `AC_DC`); case does not matter for an existing rule. The playlist is built by `refresh`. A warning tells when an ordinary playlist of that name exists.
- `save` refuses a name that a playlist without a rule has (`NameTakenError`), unless `--overwrite` is given.
- `delete NAME [--playlist]` removes the rule, and with the flag its playlist too (`undo NAME` restores the playlist, not the rule): `{"deleted": name, "playlist": name | null}`.
- `--no-refresh` skips reloading players.
- A rule in the config file that cannot be understood is left out with a warning, by a sync too: the others are listed and filled, and its playlist stays as it is.
- `starters`: rules to begin with, `[{"name", "about", "rule"}]`; `rule` can be given to `--rule` (registry `smart/starters.py`).

Rule-based playlists defined as `[smart."Name"]` tables (see `tarab/config.example.toml`): `source`, `artist`, `title` (regex), `genre`, `year_min/max`, `duration_min/max`, `in_playlist`, `not_in_playlist`, `played_min/max` within `played_within_days`, `never_played`, `added_within_days`, `where` (a filter expression), `sort`, `reverse`, `limit`, `history`. Unknown keys are rejected. Tags come from mutagen and are cached in `tags_cache.json` by file mtime (first scan shows a progress bar with ETA). What was read is saved every 3 seconds and when the scan is interrupted, so the next one reads only the rest; programs that read at the same time add to the file under `tags_cache.lock`. After an update that keeps more of the tags, all files are read once more. Smart playlists are rebuilt automatically after `sync` (unless `[sync] refresh_smart = false`) and after `scrobble` (skipped while a sync holds the library; the sync rebuilds them).

#### `tarab doctor [--fix] [--only CHECK...] [--list]`, `tarab doctor --set-aside`
Health checks (one module each in `health/`): missing external programs (those that `setup` lists; another player is as good as mpv), playlist entries pointing to missing files (fix: drop them), playlist folders out of sync (fix: relink/prune), orphan tracks (report), probable duplicates (report), stale pins (fix: unpin), a held library lock (report), credential files readable by others (fix: chmod 600), damaged files with choices of the user (report). Playlist fixes are snapshotted, so `undo` reverts them. Exit `1` while errors remain.
- `--json`: `{"findings": [{"check", "severity", "message", "subject", "fixable", "song", "action", "advice", "setting"}], "fixed": {check: number}}`. Each finding leads somewhere: it has an `action` (`find_duplicates` and `show_activity` among them; the guide lists all), is `fixable`, has a `song`, or has `advice`, a sentence with the next step or with what the repair does. A terminal prints the advice and the command of the action below the message. `setting` is the key of the setting that it is about, such as `sync.link_mode`. What is not there is `""`, and `null` for `song`.
- `--set-aside` goes on without the damaged ones of `local_additions.json`, `favourites.json`, `merged_files.json`, `daily.json`, `dismissed.json`, `lyrics_origins.json` and `playlist_covers.json`. Each is kept as `<name>.damaged-<time>`. It is never done by itself, also not by `--fix`; a terminal asks first. `{"damaged": [{"path", "holds", "lost"}], "aside": [path]}`; with `-n`, `aside` is empty.
- No sync deletes a song for want of these files. Pins are those of the last readable snapshot of each playlist, and every song that came into it since; without a readable one, all its songs. Every song in no playlist, or only in a daily one, is spared.
- `scrobble_state.json` is not among them: without it all plays would be sent again.

#### `tarab plugins`
Shows the plugin directory and, per file, what it registered or why it was not loaded. Exit `1` when something was refused or failed.

#### `tarab undo [PLAYLIST...] [--list | --to VERSION]`, `tarab undo --batch ID`, `tarab undo --tags FILE`, `tarab undo --lyrics FILE`, `tarab undo --theme`
A list of songs (`batch`) counts as one change, unless something else changes the playlist in between. Every change to a playlist file first snapshots the previous contents and pins (`<state_dir>/snapshots/`, 20 per playlist). `undo` restores the latest snapshot of the named (or most recently changed) playlist, links and pins included; running it again redoes. `--no-refresh` skips reloading players. Undoing a rename gives the old name back. Undoing the creation of a playlist removes it here and from local players, never from a music service. Snapshots of older versions have no pins; undoing those leaves the pins alone.
- Several names: each goes back by its own last change, and nothing changes unless all can (exit `2`). `--list` and `--to` take one name.
- `--json`: `{"playlist", "from" (only after a rename), "tracks", "removed", "songs_back": [file]}`; for several names `{"undone": [...]}` with one of these for each, in the order given.
- `--list`: `{"playlist", "snapshots": [id], "versions": [{"id", "until" (when it was changed, ISO 8601), "tracks", "change" (what was done then, in words)}]}`, the newest version first; without the times when the playlist did not exist.
- `--to VERSION` (an `id`) makes PLAYLIST what it was then, pins included, under its present name. The present songs become a version, so `undo` takes that back; the version stays in the list.
- `--batch ID` brings back the songs that went with one day of `recommend --daily` (`batch` in the activity log), with their lyrics, however long ago and whatever happened to that playlist since. No playlist that is there changes: the day comes back as "Recommendations DATE", with " (2)" and so on if that is taken, and has all songs that it had when it went. What came back never goes again. Broken off, the same call does the rest, in the same playlist.
  - `{"playlist", "tracks", "songs_back": [file], "taken": [file], "whole"}`: `taken` stay in the trash, since the library has another file of that name; `whole` is false for a batch of an older Tarab, of which only its own songs are known, and the date is the one on which it went.
  - When nothing can come back (it is back, deleted for good, or there is no such batch), nothing changes: exit code 2.

- `--lyrics FILE` takes back the last `lyrics edit`, `lyrics remove` or `lyrics transcribe` of a song, a second time does it again: `{"file", "lines"}` as `lyrics read` has them.
- `--theme` takes back the last change of the themes of the GUI (`theme use`, `save`, `rename`, `delete` or `import`), also of which one is on; a second time does it again. It needs no lock of the library.

#### `tarab theme [list | check | use | save | rename | delete | export | import] [NAME]`
The looks of the GUI. A theme is a file `NAME.toml` in the folder `themes` beside the settings, with only colours, numbers and choices; [the guide](docs/GUIDE.md#10c-the-look-of-the-gui) has all fields. What a file does not say is as in the present look, `Tarab`. Fields that this version does not know stay in the file.
- `list`: `{"look": {"theme", "values", "corrections", "unreadable", "brightness", "accent", "problem"}, "fonts": {"font", "title_font", "problems", "settings", "stamp"}, "present", "folder", "fields": [...], "themes": [{"name", "about", "own", "copied_from", "family", "source", "licence", "tags", "stamp", "problem", "values", "unknown", "unreadable": [{"side", "key", "back", "words", "contrast", "least", "colours"}], "corrected", "corrections", "keeps"}]}`. `values` has every field by its key, such as `corners` or `dark.background`. A file with a mistake has a `problem` and is never on: then `look` is the present one and says why. `fonts` has what the GUI has from its next start on (`""`: the usual one), in `problems` why a font that is set is not on, and the file of the settings with the time of its last change, by which the GUI sees at its start whether that still holds. `--names` has only the names.
- `check NAME [--set FIELD=VALUE ...] [--name TEXT]`: the theme as it would be with these values: what is hard to read in it, and in `corrected` the nearest colours that can be read. `--name` also tells what a theme of that name would be called, and whether the name is free. Nothing is written.
- What is hard to see is drawn a little lighter or darker: texts below 4.5 to 1, signs below 3, borders of controls below 1.75, other lines below 1.15 and the light under the pointer and the empty part of the bars, on the page and on the sidebar, below 1.1. `look.values` has the colours that are drawn, `look.corrections` (`[{"side", "key", "label", "was", "now"}]`) what they are instead of, and `look.unreadable` what stays hard to see. The files stay as they are.
- `use NAME` turns a theme on (`gui.theme`). `--brightness light|dark|desktop` chooses the side, as `gui.brightness`. `--keep-colours` leaves its colours (`gui.keep_colours` lists such themes), `--correct-colours` ends that. `--usual-fonts` goes back to the fonts of Tarab too.
- `save NAME --from THEME [--set FIELD=VALUE ...]` makes a copy; without `--from` it changes a theme of the user. `--readable` changes what is hard to read, as little as needed: the text moves before what is behind it, and the hue stays. `--use` turns it on too, and `--keep-colours` and `--correct-colours` are as for `use`. With `--was STAMP` (from `list`) nothing is written if the file is another one by now. The answer has `stamp`, that of the file now, for the next `--was`.
- `rename NAME NEW`, `delete NAME`. The themes of Tarab cannot be changed. A name that no file can have on some system is changed, as for playlists; the answer has the one that was used.
- `export NAME [-o, --output FILE|FOLDER|-]` writes a file with every field.
- `import FILE [--name TEXT]` takes a theme over without turning it on. The file may be from anybody: at most 64 KB of UTF-8 and 200 fields, no link; what it says that it is called goes through the same cleaning as any name and never says where it is written; fields that are not known are left out and named (`left_out`).
- `--dry-run` writes nothing.

#### `tarab backup [-o, --output FILE|DIR] [--audio]`
Writes one zip (mode 0600) with the playlists, all JSON state (pins, track index, scrobble positions, lyrics and genre caches...), the themes of the user, the pictures that were chosen for playlists, `.lrc`/`.words.lrc` files, `config.toml` and, with `--audio`, the audio. Not included: `secrets.toml`, the YouTube Music login, the Last.fm session (each is listed in the output), undo snapshots, and the rebuildable tag cache and search index. Secret values in config.toml (`client_secret`, passwords, tokens, API keys, logins in URLs) are emptied; a config whose secrets cannot be removed is left out. Names in the archive are relative; playlist entries are written as `../tracks/<file>`. Lists that only grow (what daily playlists spared, playlists at the top, dismissed songs, plays) are joined by a restore. Exit `1` when something could not be read (it is named).

#### `tarab restore FILE [--with-paths]`
- The whole archive is checked first (names, links, sizes, checksums, every JSON/playlist/TOML file, free space); on any problem nothing changes. `--dry-run` stops after the checks.
- Then the current state is saved to `<state_dir>/backups/before-restore-<time>.zip` (restore that file to go back) and an old config that gets replaced to `backups/config-<time>.toml`.
- Restored playlists and their pins replace the current ones (`undo` works); playlists, state entries and audio files that exist only here, or already exist here (audio), stay. Scrobble positions never move back, so no play is sent twice. A damaged local state file is kept as `<name>.unreadable`.
- What says where files are, where keys are sent and which programs run keeps this machine's values unless `--with-paths` is given: `[paths]`, `sync.mpd_playlists_dir`, `ytmusic.auth_file`, `dir`/`config`/`url` of sinks, `listenbrainz.api_url`, the addresses in `[tagging]`, `lyrics.whisper_cli`, `lyrics.whisper_model`, `download.extra_args`, and every other value that begins with `-` or is a path on another computer (`\\host\share`), except in `[smart]`. So does `phone.reach` when the backup or this machine has `home`: a backup changes nothing about who reaches this machine. The others are listed (`paths_not_used`). Of `spotify.queries` only links of Spotify, words such as `saved`, and entries that are here already come along, since spotDL opens a file that a query names; the others are listed (`queries_not_used`). This machine's secrets always stay. Comments in config.toml are lost when the two configs have to be merged.
- Players are not refreshed; run `tarab players sync`. Use `--with-paths` only with your own backups: Tarab starts the programs that the config names.

#### `tarab play [PLAYLIST] [--player mpv|cliamp|vlc|audacious] [--start N] [--shuffle[=MODE]] [--next|--queue] [--source KIND:NAME] [--background]`, `tarab play --resume [--background]`
Opens the playlist in a player (`[play] player`, else the first installed). Without a name in a terminal, pick it with fzf.
- `--start N` (also of the `play` stage) begins with the N-th song, counted from 1 in the list as it is played, so a song that is there twice is no question. The songs before it stay in mpv's list and `player previous` reaches them; other players get the list from there on. No such song: exit `2`. The `list` and `from` stages hold each song once: for the N-th line of a playlist use the command, or `list --repeats`.
- `--song FILE` (also of the stage) begins with that file, or with the copy nearest to `--start`, also when the list has changed since it was shown. Not in the list: exit `2`.
- `--shuffle[=on|smart|off]` (also of the stage) switches the shuffle mode, which stays for the next lists; without it, the present mode counts. With `--start`, that song comes first and the others follow in random order; without it, any song is the first.
- `--next` and `--queue` (also of the stage) add the songs to what plays, without a break: behind those added with `--next`, or behind all that were added. They return `{"queued": number}` instead of `{"player"}`. When nothing plays, they just play. Only for mpv.
- `--source KIND:NAME` (also of the stage) says what the songs are, for `source` in `player status`: `library`, or `playlist:`, `artist:`, `album:`, `search:`, `smart:` or `query:` and a name; `album:NAME?artist=ARTIST` tells albums with one name apart, and only then the window can show it. By default it is the playlist for `play NAME`; for the stage, it is what the pipeline begins with (`list NAME`, `from NAME`, `library`, `artist NAME`, `album NAME`, `search WORDS`), also sorted or filtered, else `query`. It stays with the list for `--resume`, and follows `playlist rename`.
- `--resume` goes on with the last list at the same song and second, with its order and its queue, without the files that are gone, and from the beginning when the list had ended. Nothing to go on with: exit `1`.
- **Where it is kept:** mpv's playlist is the only list. What mpv has no place for is in its property `user-data/musicctl`: `order` (ids without shuffle), `added` (id → `next`|`queue`), `shuffle`, `source` (`{"kind", "name", "artist"}`). `services/last_played.lua`, which runs in mpv, writes all of it to `last_played.json` when a song begins, on pause, after a change and when it ends, also without a running Tarab; if mpv is killed or the power fails, the second is that of the last of these moments. For other players Tarab writes the file at each `player` command and while `serve` has a listener. It is not in backups.
- Volume, mute, repeat and shuffle of the last player are kept in `player.json` and given to the next one. What was never set there, or in a player that a new list replaced, is up to the player's own configuration.
- mpv must be 0.36 or newer and have Lua (all common packages have it).
- `--background` (also of the `play` stage) returns `{"player"}` as soon as the first track plays. The player has no window, runs in its own session and replaces whatever Tarab started before. It quits after the last track; cliamp waits for `player stop`.
- Every other player that plays is paused first, with or without `--background`, and never closed: those of `[watch] players` and the four above, and an mpv Tarab started for another library. One that cannot be paused is a warning; browsers are left alone, and an mpv started by hand is only seen with the mpv-mpris plugin. `player resume`, `toggle` and any other action that makes a player start again do the same.
- Exit `1` with the player's own message when nothing plays within 10 s (broken files, no audio device). VLC, cliamp and Audacious need the session bus; cliamp runs only once, so close an open one first. Audacious runs as its own instance (`-9`, settings in `~/.config/audacious-9`).
- Temporary playlists and mpv's control socket live in `$XDG_RUNTIME_DIR/musicctl/` (else `<state_dir>/players/`), closed to other users, and go away with the player, also after a crash.

- `play --url URL... [--start N] [--background]` streams YouTube videos in mpv through yt-dlp, without saving them; other addresses are refused (exit `2`). With `--background`, what plays goes on until the first song is ready, then it is paused, not ended; when the preview ends or is stopped, it is what `player` controls again. If no song can be played, the music goes on and the error says why. `next` and `previous` go through the URLs. A preview has no shuffle, repeat or queue, is not in `last_played.json`, and `watch` does not count it. mpv runs without the user's scripts.

#### `tarab timer enable|disable|status daily|watch|phone [--at HH:MM]`, `timer status update`, `timer disable all`
`disable all` turns each of them off and returns a list; the uninstaller of Windows does that. While its installer replaces the files, the tasks that start this Tarab are off, in whatever name (`packaging/windows/tasks.pas`): they are turned on again when it ends, however it ends, and by the task `tarab-after-setup` when it could not. The version before is kept in `old-version` of the program folder until the new one is complete (`old-version.pas`); a setup that fails puts it back, and so does that task. The task does nothing while a setup runs, and comes again every 10 minutes until all is done; `%LOCALAPPDATA%\tarab\after-setup.log` has what came of it. A second setup ends at once (`SetupMutex`): without questions it ends with an error code, and its log says why. One that the user turned off stays off. Timers of the user's systemd (`services/timers.py`). `enable` writes `tarab-daily-recommend.service` and `.timer` to `~/.config/systemd/user` and turns the timer on: soon after midnight, or at the given time; a day that was missed is caught up. `disable` turns it off and deletes them. Units without the mark of Tarab belong to the user: they are turned on and off, never written or deleted, and `--at` is refused. All return `{"name", "enabled", "own", "at", "next", "last", "ok", "possible", "nothing_yet"}`; times are ISO 8601, unknown values `null`, `ok` is null while it runs, and when its last run had nothing to start from yet: `nothing_yet` then says why (else null). Nothing is written before `enable`. Where no systemd of the user runs (a container, WSL, another init system), every action ends with exit `1` and an error that says so and what to do instead; `status` then also returns the row, with `possible` false (else true). Nothing is written then. What systemd refuses for another reason is told as it says it.
- `watch` is `tarab-watch.service`, `tarab watch --wait` from login to logout, with no `--at`. The status also has `running` (somebody counts now: `watch.lock` is held) and `elsewhere` (that is a `tarab watch` which was started otherwise; the service waits for its end, so nothing is counted twice). `ok` tells whether systemd has it running.

#### `tarab update [now | check | get | install | skip VERSION | seen]`
New versions of Tarab itself; [the guide](docs/GUIDE.md#updates-for-programs) has the JSON.
- `now` (default) looks, shows what is new, asks (only in a terminal, and not with `--yes`) and updates. `-n` changes nothing, for every action.
- `check` asks GitHub for the newest release, which is neither a draft nor a prerelease. `--if-due` asks at most once in 24 hours and never with `update.mode` `off`; then, and without a network, it gives what is remembered.
- The notes of the version that runs (`installed_notes`) stay remembered when a newer release is found. If they are not known, as after an installation by hand, GitHub is asked for exactly that version (`releases/tags/vN.N.N`): at most once a day, not with `update.mode` `off`, and always when the user looks. Without an answer they are `""`, and that is no error.
- `get` downloads what this computer needs into `<state_dir>/update/VERSION/`. A file gets its name only when its size and SHA-256 are those that GitHub gives and that `SHA256SUMS` of the release has.
- `install` puts it in place without a question, after `get` without a network for that. `--after PID` waits until that process has ended (at most 3 minutes); `--open-gui` opens the GUI at the end, also after an error, with the `--config` that this command was given. One update runs at a time (`update.lock`), and none while Tarab changes, syncs or downloads (exit `3`, with what runs), or, except on Windows, while the GUI is open.
- `install --if-idle` is what `tarab-update` runs once a day with `update.mode` `auto`. It does nothing in another mode, for a skipped version, and while the GUI is open, music plays or Tarab is busy. `config set update.mode` turns this timer on and off, and `update check` does it after a change by hand; only the config that Tarab finds without `-c` can do that, also when `-c` names it, and another one refuses `auto`. A version that did not go in place is tried again after 20 hours, 3 days and 7 days at the earliest, and then no more by itself; a newer one starts anew.
- A release is new when the command or the GUI is older than it; the GUI is asked with `--version`, only by `update`, and one that does not answer within 10 seconds does not count. When only the GUI is older, `get` and `install` are about its archive alone: neither uv nor git runs, the clone may be in any state, and after an error the GUI before is back. On Windows the installer replaces both.
- `skip VERSION` is remembered as `skipped`; `seen` forgets `failed`.
- How: with uv (`uv`, `checkout`), `uv tool install` makes the new environment in `.musicctl-update` beside the present one, with the packages, extras and Python of `uv-receipt.toml`; the new command and GUI have to run and say their version. Then the two environments trade places in one step (`renameat2`), the GUI is installed with its `install.sh`, and a clone goes forward to the tag (`git merge --ff-only`), in this order; before that the command has to start as the old version, and after it as the new one. Places behind links are written in both forms. Ctrl+C does not reach the merge. When it is cut off, the files that are surely of the release (their content, or the beginning of it) are taken out of the clone again, and others stay. git runs without the hooks and the `core.fsmonitor` of the clone, never squashes or stashes, and never replaces a file that it ignores; with `merge.verifySignatures` it refuses a release that is not signed. After an error all of it is taken back. The new environment has the file `musicctl-update.json` until everything is done: whoever starts Tarab and finds it after the updating process has ended takes the update back, or finishes it if both are new, and begins again. An installation with options of uv that Tarab does not know is not touched. On Windows the installer of the release runs apart from Tarab, which it ends; whether it worked is told by the version that is there afterwards. A PowerShell without a window waits for it, writes the code that it ended with, or why Windows did not start it, into `<state_dir>/update/ended`, and opens the GUI if none is open.
- Addresses are built from the version (`N.N.N`) and one constant. Only https, and only servers of GitHub. For tests, `TARAB_RELEASES` may be `http://127.0.0.1:PORT`.

#### `tarab phone on|off|status|password|serve [--wait]`
The songs and playlists for a music app on the phone, over the Subsonic API (`tarab/phone/`, a process of its own, apart from `serve`).
- `serve` answers until SIGTERM or Ctrl+C, once per library (`phone.lock`); `--wait` takes over when another one ends. It begins anew when the config or the password changed, also for phones that are connected. A config that cannot be used is a warning, and the old one stays in use.
- `on` has the system run it, as `timer` does for `watch` (`tarab-phone`), and makes a password when there is none. `off` ends that.
- `password` makes a new one (123 bits) and is the only place that shows it. It is `phone.password` in `secrets.toml`, not in `config secret`, and not in the activity. `serve` refuses the command, since every client hears what a command says; its method `phone_password` gives `{"user", "password"}` to the one that asks.
- `[phone] reach`: `tailscale` (default) listens on 127.0.0.1 only, `home` on all addresses. Whoever has an address of the internet is not answered in either case, and no request whose `Host` is a name from the internet: only an address, a name without a dot, one of `.ts.net`, or one that only a network at home gives (`.local`, `.lan`, `.home`, `.home.arpa`, `.internal`, `.localdomain`, `.fritz.box`).
- `status`: `{"on", "running", "possible", "why", "ok", "reach", "addresses", "user", "has_password", "last_seen": {"at", "app"} | null, "apps": [{"name", "system", "page", "tried": "requests"|"emulator"|"phone", "hint"}]}`. `on` and `off` return the same.

#### `tarab player [status|last|pause|resume|toggle|next|previous|seek|volume|shuffle|repeat|mute|queue|stop] [VALUE...] [--player NAME]`
- `shuffle [off|on|smart]`, `repeat [off|all|one]`, `mute [on|off|toggle]`: without a value the next mode. The song goes on without a break; `shuffle off` brings the original order back, from the present song on. `smart` prefers favourites and what was not heard lately, and keeps the songs of an artist apart (`services/shuffle.py`). Smart shuffle and mute need mpv; other players are asked over MPRIS. Without a player, shuffle and repeat are kept for the next list.
- `queue`: the whole list, also what was before: `[{"position" (from 1), "id", "file", "label", "artist", "artists" (each one that the file names; `[]` without a file), "title", "duration", "current", "turn" (0 now, 1 next…, also over the end with `repeat all`; null: does not come), "added" (by the user), "source" (the name in the `source` of the status, or "")}]`; `[]` when nothing plays.
- `queue jump N`, `remove N...`, `move N... TO` (several go together to where the first is then at `TO`, in the order they have in the queue, or to the end if fewer fit; one `undo`), `clear` (all after the present song), `undo` (the last change; again: redo). `N` is a position, or an `id`, which stays with its song while others move: an `id` that is gone is exit `2` and changes nothing. A song moved between added ones counts as added, and one moved away from them no more. Changes return the status. They need mpv.
- `last`: what `play --resume` would play, with the fields of `status` (`player` is `null`, `state` is `stopped`), or `null`.
- `previous` goes to the start of the song after its first 3 s and on the first song, else to the song before. `next` on the last song says so and changes nothing, exit `0`.
- Every action returns the status after it: `{"player", "state": "playing"|"paused"|"stopped", "artist", "title", "album", "file", "position", "duration", "volume", "can_seek", "has_next", "has_previous", "muted", "shuffle", "shuffle_modes", "repeat", "queue_version", "source", "url", "preview", "artists", "album_artist", "liked"}`. `artists` has each artist of the song, `artist` all in one text; `album_artist` is that of the whole album, without a tag for it the first artist. `preview` is true for a song that is streamed and not in the library, from `url`. `source` is what was chosen to play, `{"kind", "name", "artist"}` (see `play --source`; `artist` is that of an album, else `null`), or `null` for a player that Tarab did not start. `shuffle_modes` lists what `shuffle` can be set to now. `queue_version` is another number after each change of what `queue` returns, also when the next song begins. Times are seconds, unknown values `null`, `file` is set for files in `Tracks/`. Nothing running: `player` is `null`, and volume, mute, shuffle and repeat are those that the next player gets; exit `0` for `status` and `1` for the others.
- `seek SECONDS|+N|-N` stays inside the track (at most 1 s before its end); `volume` takes 0 to 100. What a player cannot do, or does not do within 2 s, is an error.
- Player: the one Tarab started, else one that plays, else the paused one that got the last command. Only `[watch] players` and the four above are looked at, unless `--player` names another MPRIS player (`spotify`, `firefox`).
- `stop` quits a player Tarab started; others get an MPRIS `Stop`.
- mpv is reached through its JSON IPC socket, so it needs no plugin, but only when Tarab started it (with or without `--background`; this replaces an `input-ipc-server` of `mpv.conf`). All others are reached over MPRIS (`busctl`).
- **Media keys** (Linux): for each mpv it starts, with or without `--background`, Tarab runs `python -m tarab.services.mpris_server` once the music plays. It offers `org.mpris.MediaPlayer2.tarab` with everything of the `Player` interface but `OpenUri`; commands do what `tarab player` does, so `Stop` and `Quit` end the player. `CanRaise` is false. `Shuffle` is true for `smart` too. The process ends when mpv's socket closes, however mpv ends. Of two players the newer one has the name; it goes back to the other one afterwards. If mpv itself is on the bus (plugin mpv-mpris), it leaves. Without a session bus it is not started; what goes wrong is in `media-keys.log` next to the players' folders, and never stops the music. Tarab itself ignores this name, so nothing is paused, shown or scrobbled twice.

#### `tarab config [path|show|options|set|unset|secret|init|edit|restore|migrate]`
- `options [WORD [WORD]]`: every setting, in the groups that the GUI has too (`tarab/settings/groups.py`), or those that the words find, with label, help, type, default, limits, choices (and whether each can work here now), present value and origin; the secrets without values; the choices of `push --privacy` and `export --format`. The JSON is in docs/GUIDE.md. The table is `tarab/settings/`: it takes defaults and limits from the code that uses them, and choices from the registries, so those of plugins are in it. The window shows its settings from this answer.
- `set KEY VALUE` / `unset KEY`: change one setting, e.g. `config set sync.link_mode symlink` or `config set 'smart."On Repeat".limit' 30`. VALUE is TOML, else plain text. Comments, order and formatting stay, and so do the file's mode and a symlink to it. The result must load, and the value must be one that `config options` allows (names in any case; for a setting that is not in the table, as of a plugin, the type of its present value); otherwise nothing is written. A name that is not a setting is refused, with the most similar one; only a table that Tarab does not have, as of a plugin, takes any name. Secrets are refused: they belong to `config secret`. Settings inside inline tables or `[[lists]]` need `config edit`.
- `secret [KEY] [--clear]`: without KEY, which keys and passwords Tarab can use, whether each is set, where it comes from and where to get it. With KEY it asks for the value at a hidden prompt, or reads it from standard input, and saves it in `secrets.toml`; `--clear` removes it. The file is replaced as a whole and is readable only by its owner from the first byte (on Windows it has the rights of `%APPDATA%`); other keys and comments stay. It says so when the environment has one, which counts before the file. No output, log line, event or row of `activity` has the value or a part of it. A value as an argument, an unknown KEY and `config secret` inside a program are refused without repeating them. The table is `SECRETS` in `core/secrets.py`.
- `show` prints `***` for secrets (`client_secret`, passwords, tokens, API keys, logins in URLs, such options in `extra_args`).

`path --json` also returns `state_dir`, where a running server leaves its `serve.json`. `init` writes `tarab/config.example.toml` (never overwrites); `migrate` copies the legacy spotify-sync config to `~/.config/tarab/config.toml` (the old file stays).

#### `tarab completion zsh|bash|tcsh`
Prints a completion script (`tarab completion zsh > ~/.zfunc/_tarab`); `--install` writes a loader to the usual place of the shell, which asks Tarab for the script once in each shell, so an update needs no new install. For what an argument takes, the script runs `tarab completion values KIND -- WORDS`, where `WORDS` is the command line so far: one value in each line.

#### `tarab tag genres`
Fill missing genre tags (`--overwrite` replaces existing ones) from artist genres: MusicBrainz first (no account, ≤ 1 request/s), then Last.fm when `lastfm.api_key` is set, then configured plugin providers (`--source` picks the order). Results are cached per artist in `genre_cache.json` (unknown artists are retried after 30 days); `--max N` genres per file (default `[tagging] max_genres` = 2). Tags are written in place, so playlist hardlinks keep pointing at the tagged file. `--dry-run` shows examples without writing. With `[tagging] auto_genres = true`, a sync that downloaded tracks tags new files automatically.

#### `tarab tag edit FILE [--title T] [--artist A ...] [--album B] [--year Y] [--genre G ...]`
Changes what the tags of one song in `Tracks/` say. Only the named tags change: the others, the cover, the lyrics, the sound, the name of the file and the time when it was added stay. An option given several times sets several values, `""` removes the tag; title and artist cannot be empty, and `--year` is `YYYY`, `YYYY-MM` or `YYYY-MM-DD` (else exit `2`, and nothing changes). Playlists, likes and plays know a song by its file, so they keep it.

- **Safe:** the tags are written into a copy that then replaces the file, so there never is half a file; the hard links in the folders of the playlists are made again to the new one. When something fails, the file and what undo knows are as they were; a song that a player has open is refused on Windows, with what to do. The copy is called `.musicctl-….part`, which nothing takes for a song.
- **Undo:** `undo --tags FILE` puts back what the last edit changed, a second time does it again. `<state_dir>/tag_edits.json` has what was said before and after, the last 20 edits of each song. If something else changed these tags since, it fails (exit `1`) and changes nothing.
- `--json`: `{"file", "before": {name: [value]}, "after": {name: [value]}}` with what is different; `undo --tags` returns `{"file", "tags": {name: [value]}}`. `show --json` has `tags`, the values of the five as they are in the file, `null` if it has no tags that can be changed (WAV).

#### `tarab tag clean|cover|gain`
Repair tags in MP3, FLAC, Ogg Vorbis, Opus and M4A files (WAV is skipped). A copy of each file is changed and then takes its place, so a run can be stopped at any moment; it needs room for one more song. Names, lyrics, other tags and the "added" time stay, and the links in the folders of the playlists lead to the new file. Another hard link to the song, outside of the library, keeps the old tags. `tag genres` and `lyrics` write in the same way. `--dry-run` previews. Exit `1` when a file failed. As a pipeline action: `"list Liked | tag gain"`.
- `clean`: strips download noise from artist and title ("(Official Video)", "[HD]", "| Official Audio", "VEVO", the artist repeated in the title). "(feat. X)", "(Live)" and "(Official Remix)" stay. Fills a missing album and year from MusicBrainz.
- `cover`: embeds missing art from the Cover Art Archive (500 px).
- `gain`: ReplayGain 2 track gain (reference -18 LUFS) and sample peak, measured with ffmpeg's `ebur128` filter on all CPU cores. Opus gets `R128_TRACK_GAIN` (-23 LUFS) instead. `--overwrite` measures again. Silent files get no gain.
- **MusicBrainz:** 1 request per 1.1 s. Title, artist, version and length must match; compilations and other artists' releases are not used. Songs it does not know are asked again after 30 days (`release_misses.json`, `cover_misses.json`); network errors are never cached, and 5 in a row stop the lookups of that run.

#### `tarab lyrics [live|check|fix|plugin|transcribe|read|edit|remove]`
- **Word timing everywhere:** word-timed lyrics (`<track>.words.lrc`, enhanced LRC from NetEase) are highlighted word by word; songs with only line timing get words estimated by syllables.
- `live` (default; **Alt+y** shows/hides it from the i3 scratchpad via `contrib/i3/`, staying in sync while hidden): follows cliamp; sung words in mauve, the current word filling; past lines fade, next lines dim; `+`/`-` per-track offset, `q` quit.
- `plugin`: installs and trusts the cliamp **Lyrics visualizer** — `tarab/lyrics/wasm/lyrics.wasm` for cliamp 3 and later, `tarab/lyrics/cliamp_lyrics.lua` for older ones (cliamp 3 ignores Lua). It copies the file into cliamp's `plugins/` and runs `cliamp plugins trust`, so it also updates an installed one. The module is built from the Go source beside it by `wasm/build.py` and committed, so installing needs no Go; CI rebuilds it and fails when it differs. Press `v` in cliamp until "Lyrics" (`V` fullscreen). Config `[plugins.lyrics] offset`, `truecolor`, `rtl` (`"visual"`, `"kitty"` or `false`; cliamp 3 gives plugins no environment, so kitty is only detected by the Lua plugin).
- **Arabic / right-to-left:** both views shape Arabic (joined letters, lam-alef) and lay lines out right to left (English words inside keep their order); the sweep runs right to left. Turned off automatically on terminals that do bidi themselves (Konsole, mlterm) — `[plugins.lyrics] rtl = false` for the plugin.
- `check`: tracks by state (`ready`, `fixable`, `machine`, `plain`, `missing`).
- `fix [--no-fetch] [--no-words]`: pipeline per track — embed timed lines into USLT (+ SYLT, `.lrc`), fetch line timing (`[lyrics] line_sources`, default lrclib → netease), fetch word timing (`[lyrics] word_sources`, default netease). Misses are cached 30 days. Songs whose lyrics were edited or removed by hand are left alone and named in `by_hand`.
- `read TRACK`: the lyrics as data: `{"file", "state", "origin", "origin_in_words", "can_transcribe_again", "can_undo", "text", "text_with_words", "lines": [{"start", "end", "text", "words": [{"start", "text"}]}]}`, in seconds. `start` and `end` are `null` in lyrics without times; `words` is empty unless the times of the words were measured. `origin` is `edited`, `removed`, `speech` (Whisper), `file` (they came with the song, or Tarab does not know), the name of a lyric source such as `lrclib`, or `""` (no lyrics). `origin_in_words` says it for people. `text` is the lines as somebody edits them: one line each, `[mm:ss.cc] words`, or only the words without times. `text_with_words` is the same with the time of each word, `[mm:ss.cc] <mm:ss.cc>two <mm:ss.cc>words`, and `""` when none were measured.
- `edit TRACK` with one of `--text TEXT`, `--lines JSON` and `--from FILE` (`-`: stdin): makes these the lyrics, wherever those before were from. JSON is `lines` of `read`; only `start` and `text` are needed. TEXT is `text` or `text_with_words` of `read` after an edit. In `text`, a line keeps the times of its words, also when it was moved or corrected: a word in the place of another has that one's time, and a new one goes with the word before it. In `text_with_words` the times are those that it shows, and a line whose words run backwards is named with its number. FILE is an `.lrc`, with the times of the words or without, or a text without times. Either every line has a time or none: a line without one, or with one behind its words, is named with its number, and only heads such as `[ar:…]` and empty lines are left out. A time has hundredths of a second, and lines are sorted by it. A line that is moved with its `words` takes them along; `words` that are not those of `text` go. What cannot be saved changes nothing (exit `2`).
- `remove TRACK...`: removes the lyrics and leaves the song: the `.lrc`, the `.words.lrc`, and the lyrics in its tags.
- **By hand:** `edit`, `remove` and `transcribe` (also with `--force`) change the files beside the song and its tags (MP3, FLAC, Ogg Vorbis, Opus, M4A). `<state_dir>/lyrics_origins.json` notes it, with what was there before: `undo --lyrics FILE` puts exactly that back, a second time does the change again. Nothing overwrites edited lyrics: no `fix`, sync, `transcribe --force` or `library add`. Removed ones come back only by `undo`, or when `fix` or `transcribe` names this one song alone.
- `transcribe [TRACK...] [--language LANG] [--force] [--no-fetch]`: opt-in speech-to-text for tracks without lyrics, named or piped in; never run by `sync` or `fix`. Looks for real lyrics first (as `fix` does), then runs `[lyrics] whisper_cli` (default `whisper-cli`, whisper.cpp) with `[lyrics] whisper_model` at lowest priority on at most 4 threads. Nothing is ever downloaded.
  - Writes only the `.lrc`, with `[by:Tarab speech-to-text, machine-generated]` as first line; tags are untouched. This is the state `machine`: searchable, shown by `show` as `lyrics_by` (`lyrics_from` says in words who any lyrics are from), and replaced by `fix` once a source has real lyrics.
  - Known hallucinations are dropped (`[Music]`, subtitle credits, a line repeated 5+ times in a row); nothing is written when no words remain.
  - Tracks with any other lyrics are always skipped; `--force` only redoes machine-made ones, and with `--no-fetch` nobody looks for real ones first. The library lock is held only while writing. Exit `1` when a track failed; the others are still done.
- **Sync:** new downloads go through the same pipeline after every sync (`[lyrics] after_sync = false` to disable).

#### `tarab refresh`
Re-import `.m3u8` playlists into `cliamp` and run `rmpc update`; with `-p, --playlist NAME [...]` only these.

#### `tarab like [FILE...] [--toggle]`, `unlike [FILE...]`, `liked`
Liked songs are a normal playlist: `like` adds files of `Tracks/` to its end and pins them as `add` does, so a sync keeps them; `unlike` takes every copy out, also of a song whose file is gone. Without a file: the song that plays (exit `1` if nothing plays, or it is not in the library). `--toggle` turns each around, `--no-refresh` skips reloading players.
- The playlist is `[library] liked`, else the first of `Liked`, `Liked Songs` and `Favourites` that exists, else a new `Liked`. The first like into another one than `Liked` writes the setting, so that a later `Liked` does not take its place. `playlist rename` changes the setting too; a deleted one is made again by the next like. `undo` works.
- `--json`: `{"playlist", "liked": [files], "unliked": [files]}` with what changed. `liked` returns `{"playlist", "files"}`. `liked` is also a key of songs in `list`, `query`, `show`, `artist` and `album`, of the status of the player, and the filter field `liked:yes`.
- An unliked song that a synced service still has comes back with the next sync: a warning says so.
- `recommend` starts from liked songs when nothing was played yet. Likes are sent nowhere, except with the playlist itself (`push`).

#### `tarab reveal FILE`
Shows a file of `Tracks/` in the file manager: asks the desktop (`org.freedesktop.FileManager1.ShowItems` on the session bus), which selects the file, else opens the folder with `xdg-open`. Exit `1` if the file is not there or neither works. `--json`: `{"file", "folder", "selected"}`.

#### `tarab unpin`
Remove a track from `local_additions.json` (`tarab unpin <playlist> <filename>`).

---

## 6. Automation (`systemd` User Timers)

- `spotify-sync.timer` ([service](~/.config/systemd/user/spotify-sync.service), [timer](~/.config/systemd/user/spotify-sync.timer)): Daily Spotify playlist sync.
- `tarab-daily-recommend.timer` ([service](~/.config/systemd/user/tarab-daily-recommend.service), [timer](~/.config/systemd/user/tarab-daily-recommend.timer)): Daily `<Weekday> Recommendation` generator (`--daily --if-due`), also written by `tarab timer enable daily`.

- `tarab-watch.service` (optional, in `contrib/systemd/`, also written by `tarab timer enable watch`): live scrobbling with `tarab watch`.

Both timers use `OnCalendar=daily` and `Persistent=true`.

---

## 6b. Design decisions (deviations from the v1 plan)

- **argparse instead of Typer/Rich.** Global options must work both before and after the
  subcommand (spec §5), which Typer does not support; completion comes from `shtab`, progress
  bars from a small built-in renderer. No colour is printed, so `NO_COLOR` needs no handling.
- **JSON state files; SQLite only for the search index,** a cache that can be deleted. History is re-read from its source, scrobbling
  uses per-target cursors, and ids/caches are small maps; atomic JSON files keep every state
  file inspectable and remove a migration layer.
- **YouTube Music push = command + opt-in sink.** Pushing changes an online account, so it
  never happens unless `push ytmusic` is run or `[sinks.ytmusic] enabled = true`.
- **Server sinks (Subsonic, Jellyfin) are tested against fake HTTP servers only;** no media
  server is installed on this machine.

## 6c. Desktop GUI (`gui/`)

A separate Rust crate (Linux and Windows, CPUI), not part of the Python wheel and with its own CI workflow. It holds no
library logic: its `Client` trait (`gui/src/state/client.rs`) runs commands through `tarab serve`, with
`start`, `cancel`, `jobs` and `GET /events` for long work and live changes. It uses the server named in
`<state_dir>/serve.json` if that serves the same config, else starts its own with `serve --with-stdin`, which ends with it. Keep the
fields it reads in the answers. Build and use: `gui/README.md`.

## 7. Extending `tarab`

Every extension point is a `Registry`. Built-ins register on import; external packages can
register through Python entry points (`tarab.commands`, `tarab.sinks`,
`tarab.formats`, `tarab.providers`, `tarab.history`, `tarab.checks`,
`tarab.sources`, `tarab.filter_fields`, `tarab.stages`, `tarab.lyric_sources`,
`tarab.genre_providers`, `tarab.home`) without editing this repo.

**User plugins** (`plugins.py`): `cli.main` runs every `*.py` file in `~/.config/tarab/plugins/`
once, before the parser is built, so plugins can add commands. A worked example is in
`docs/GUIDE.md` (section 12).

- The directory is fixed: it does not follow `-c` or the current directory.
- The directory, its files and their parent directories must belong to the user or root and not be
  writable by group or others (sticky parents such as `/tmp` are fine). Otherwise they are refused.
- No `.pyc` files are read or written for plugins.
- If a plugin raises, registers an item of the wrong type, or breaks the command parser, everything it
  registered is undone and a warning is logged (also in the JSON `meta.warnings`).
- `[plugins] enabled = false` switches it off. If the config cannot be read, nothing is loaded.
- A new registry must be added to `REGISTRIES` in `commands/extension_points.py`.

- **New subcommand:** add `commands/<name>.py` defining `configure(parser)`, `run(ctx) -> int`
  and `COMMAND = register(CommandSpec(...))` (set `mutates=False` for read-only commands so they
  skip the lock, `interactive` when it needs a terminal, so `serve` refuses it, and `check` if the
  arguments can be wrong in ways the argument parser does not see). `title` says in plain words what a run
  does, for the activity log ("" for runs that only read), and `secrets` which arguments it must not contain; `kind` is `task` for long work that can be repeated.
  Write numbers with `ui.plural.count(35, "song")`. Then name it in `commands/built_in.py`: only the module of the command that runs is loaded, so what only one action of it needs is imported there.
  For progress and cancel in `serve`, report steps through `ctx.steps()` or `ctx.progress()`, start long programs with
  `core.jobs.run`/`Popen` and threads with `core.jobs.JobThreads`. Never catch `BaseException` without raising it again.
- **New service to pull from:** implement `Remote` (`fetch`, `known_ids`, `remember`) and register it in `REMOTES` (`remotes.py`, entry points: `tarab.remotes`); call `push_started`/`push_finished` around its push so removals can be proven.
- **New player/app/service:** add `sinks/<name>.py` implementing `Sink` (`default_enabled`,
  `export`, `refresh`) and register it. It receives every playlist write automatically and can
  be toggled with `[sinks.<name>] enabled = true|false`.
- **New playlist format:** add `formats/<name>.py` implementing `PlaylistFormat` (`parse`, `render`) and register it in `FORMATS`.
- **New remote playlist source:** add `sources/<name>/` implementing `Source` (`configured`, `fetch` → `RemoteTrack`s, `download`) and register it; `tarab sync <name>` and the sync engine (index, pins, links, sinks) work unchanged.
- **New download source:** add a `UrlProvider` (`matches`, `download`) to `download/providers.py`
  or a new module that registers in `URL_PROVIDERS`.
- **New filter field:** `FIELDS.register(name, Field(kind, get, help))` in `language/expr.py` (entry points: `tarab.filter_fields`); it works in `where`, as an option of sources, and in smart playlists.
- **New pipeline stage:** a function decorated with `@stage(name, kind, help, configure)` in `query/sources.py`, `filters.py` or `actions.py` (entry points: `tarab.stages`). `clauses=("words",)` lets it be called as a clause, `takes_clauses=True` lets clauses follow it, `takes_filter=True` gives it a parsed filter as `args.filter` (`query/base.py`).
- **New health check:** add `health/<name>.py` implementing `Check` (`run`, `fix`) and register it.
- **New playlist operation:** add a function in `ops/` that works on `PlaylistStore`
  (`load`/`load_required`/`save`), then expose it with a command.
