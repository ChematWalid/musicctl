# Tarab — user guide & cheatsheet

Everything you can do day to day, grouped by task. For exact flags of any command:
`tarab <command> --help`. Quick help in the terminal: `tldr tarab`, or press
**Ctrl+G** (navi) and type `tarab`.

---

## 0. Setup (one time)

On Windows, begin with [WINDOWS.md](WINDOWS.md): the installer, and the programs that Tarab uses.

`tarab setup` asks everything that is needed, one question after another, and tells which programs are missing
and how to install them here. Everything can be answered again later.

The window asks the same when it starts without a library, and again with **Settings, Library, Run the setup again**.
**Show the programs** beside it lists the other programs at any time, without the questions.

```sh
# shell completion: commands, flags, and what they take: songs, artists, genres, playlists, settings, filters...
tarab completion zsh --install && rm -f ~/.zcompdump* && exec zsh

# where is my config? create / edit it
tarab config path
tarab config edit            # $EDITOR
tarab config restore         # a broken file: back to the last one that could be read; the broken one is kept
tarab config options                      # every setting: what it is now, and what it can be
tarab config options dark mode            # only what these words find, also words that Tarab does not use
tarab config set sync.link_mode symlink   # one setting; comments stay (`unset KEY` removes it)
tarab config migrate         # copy ~/.config/spotify-sync/config.toml -> ~/.config/tarab/

# logins (only what you use)
tarab auth ytmusic --clipboard   # copy a 'browse' request's headers in DevTools first
tarab auth lastfm                # open the URL, approve, then:
tarab auth lastfm --finish
tarab auth spotify               # only for private playlists / Liked Songs
tarab auth status                # which logins work (--check asks the services)
tarab auth lastfm --logout       # delete a saved login

# check everything is healthy
tarab doctor
```

```sh
# keys and passwords of services (never in config.toml)
tarab config secret                       # which there are, whether each is set, and where to get it
tarab config secret lastfm.api_key        # asks for it, and does not show what you type or paste
wl-paste | tarab config secret lastfm.api_key   # or reads it from another program
tarab config secret lastfm.api_key --clear      # removes it
```

They are in `~/.config/tarab/secrets.toml`, which only you can read, and in no backup. An environment variable such
as `TARAB_LASTFM_API_KEY` counts before the file; `config secret` says so when one is set. No output ever has the value
or a part of it, and it cannot be given as an argument: that would stay in the history of the terminal.

### The settings

The GUI and `tarab config options` have the same groups in the same order. In each, the usual things come first and the
rare ones last:

| Group | What is in it |
| --- | --- |
| **Appearance** | Light, dark and accent · Fonts · Theme |
| **Playback** | Playing music · What you listen to |
| **Recommendations** | What you like · New playlist each day |
| **Library** | Your library · Add songs from a folder · Setup · Paths of the folders |
| **Downloads** | New songs · Where songs come from · spotDL |
| **Lyrics and tags** | Lyrics · Lyrics written down by listening · Genres and covers |
| **Accounts** | Logins · User names · Keys and passwords · Ways to log in |
| **Sync** | Playlists to follow · What a sync deletes · After a sync |
| **Phone** | Your songs on the phone · The way to the phone · What the app has to know · Apps |
| **Players and devices** | Playlists as folders · Copies of your playlists for others |
| **Updates** | Updates of Tarab |
| **Plugins** | Plugins |

The field **Find a setting** in the GUI looks in all of them, and knows other words too: “dark mode”, “colours”, “folder”,
“login”. The arrows go from group to group, Tab goes into the open one.

---

## 1. Global options (work before or after the command)

| Option | Effect |
| --- | --- |
| `-n`, `--dry-run` | show what would happen, change nothing |
| `--json` | one JSON envelope `{ok, command, data, error, meta}` (for scripts) |
| `-q` / `-v` | quiet / debug logging |
| `-c FILE` | use another config file (must exist) |
| `--lock-timeout S` | wait S seconds if something else changes the library or downloads (default 10) |

Exit codes: `0` ok · `1` partial failure · `2` bad input / missing playlist · `3` library busy.

---

## 2. Adding and removing songs

```sh
tarab add "Juno Reed - Harbour" -p Liked                # search (spotDL, then YouTube)
tarab add "https://music.youtube.com/watch?v=..." -p Party  # YouTube / YT Music URL
tarab add "https://open.spotify.com/track/..." -p Liked   # Spotify URL
tarab like                                                # the song that plays; `like --toggle` for a key
tarab unlike "Artist - Title.mp3"                         # `liked` lists them; config: [library] liked
tarab reveal "Artist - Title.mp3"                         # its file in the file manager
tarab add ~/Downloads/song.mp3 -p Liked                  # local file
tarab add "Artist - Title" -p Liked Party --at end       # several playlists, at the bottom
tarab add "..." -p Liked --at 5                          # position 5 (1-based); -1 = last
tarab config set library.add_to bottom                   # where songs go without --at (default: top)
tarab add "..." -p Liked --no-dupes | --force | --move   # duplicate handling
tarab add --from-playlist Gym -p Liked --no-dupes        # whole playlist into another
tarab add "..." -p Liked --yt                            # force YouTube search

tarab rm Liked 3                 # remove song #3
tarab rm Liked "harbour"         # remove every song matching text
tarab rm "harbour" -p Liked Party  # same, in several playlists
tarab undo                       # revert the last playlist change (again = redo)
tarab undo Liked Gym             # the last change of each; if one has none, nothing changes
tarab undo Liked --list          # how it was before each of its last 20 changes; a list of songs is one
tarab undo Liked --to 20261221T140305123456Z   # go back to one of them (undo takes that back)
```

**When YouTube refuses.** After many downloads, YouTube can take your computer for a robot. A list then waits and goes
on, more slowly. If that does not help, it stops and says how many songs are left. They are not lost: run the same
command again later, and it adds only what is missing. If it happens again and again, you can lend yt-dlp your login:

```sh
tarab config set download.cookies firefox          # the browser where you are logged in
tarab config set download.cookies ~/cookies.txt    # or a file with cookies
tarab config unset download.cookies
```

YouTube then sees your account and can block it for many downloads, so nothing is chosen until you do it. On Windows,
only Firefox lets other programs read its logins.

Playlist names are case-insensitive (`liked` = `Liked`). Songs added by hand are **pinned**:
the daily Spotify sync keeps them (`tarab unpin PLAYLIST FILE` to stop that).

A search takes only the song you asked for: same title and artist, about the same length if it is
known, and no live version, cover or remix unless you name it (`"Juno Reed - Harbour (Live)"`). If
there is none, nothing is downloaded, and you see the closest results. Add one of them by its link: a
link is always taken as it is. A title in other letters (Arabic for a Latin one, or the reverse) cannot
be compared, so it comes first among them. Some words without " - ", such as `tarab add "juno reed harbour"`,
are looked for on YouTube alone and show the results in a few seconds.

For programs, `--json` has these results too, with exit code 1:

```json
{"ok": false, "command": "add",
 "data": {"track": null, "choices": [
   {"title": "Juno Reed - Harbour (Live)", "channel": "Juno Reed", "seconds": 231,
    "url": "https://www.youtube.com/watch?v=...", "why": "it is \u201clive\u201d",
    "cover": "/home/me/.local/state/tarab/choices/....jpg"}], "not_downloaded": [...]},
 "error": {"type": "ExitCode", "message": "No search result is \u201cJuno Reed - Harbour\u201d. ...", "exit_code": 1}}
```

`choices` has at most five, the closest first, and none when the search found nothing. `seconds` is 0
and `url` is empty when they are not known. `why` is empty after a search for some words; `cover` is a picture on
this computer or `null`, and only `add` has it. `batch` has the same list for each row in `data.failed`,
and `import` for each song in `data.imports[].failed`. Both have `song`, `why`, `artist`, `title` and
`choices`: with `--artist` and `--title`, another video gets the name by which the same file finds it the
next time. The two are empty when only a search text was given, or when the song failed for another reason.

`recommend` (also `--daily`), `pull` and `add` (also of piped songs) have the same rows in `data.not_downloaded`, with the
`playlist` that the song was for; `data.failed` is how many. A song that comes with a link, as each recommendation
does, is downloaded from that link and not searched for. The texts in `meta.warnings` name no command: a terminal
prints the one that adds another result on the line after the text.

Batch from a CSV/JSON request list (`url,artist,title,playlist,position`):

```sh
tarab batch songs.csv -p Liked --no-dupes
```

---

## 3. Looking at your library

```sh
tarab list                      # playlists with their songs and playing time
tarab list --playlists --sort last_played   # or name, tracks, duration, plays, updated, created, artists
tarab list --playlists --kind smart         # or own, daily, followed (copied from a service)
tarab list Liked                # numbered songs ([pinned] marks local additions)
tarab list --names              # names only (scripts)
tarab diff Liked Party          # shared / only-in-each
tarab diff Liked --remote ytmusic   # what changed on the service since the last push or pull
tarab home                      # what to put on now: go on, on repeat, long not heard, new
tarab query 'home on_repeat | play'   # also: forgotten, new
tarab stats --top 10            # disk usage, playlists, top artists/songs
tarab stats forgotten           # favourites you have not played for 6 months
tarab stats trends streaks      # plays per month, days in a row
tarab wrapped                   # your year in music
tarab stats genres decades coverage   # what the library holds; `stats all` = everything
tarab history -l 30             # recent plays
tarab artists --sort plays      # every artist; `albums` lists the albums
tarab artist "Juno Reed"        # albums, songs and playlists of one
tarab album "Hits" --artist "Various Artists"   # --artist only where several have the name
tarab query 'album "Harbour" | play'
tarab play                      # pick with fzf, play in mpv
tarab play Liked --player cliamp --shuffle   # stays on for the next lists
tarab play Liked --background   # returns at once; works without a terminal; pauses other players
tarab play Liked --start 12     # begin with the 12th song
tarab play --resume             # go on where the last list stopped (tarab player last shows it)
tarab player                    # what plays now (--json for scripts)
tarab player toggle             # also pause, resume, next, previous, stop
tarab player seek +30           # or 90, or -10
tarab player volume 60          # 0 to 100; also: player mute
tarab player shuffle smart      # or on, off; also: player repeat all|one|off
tarab play Gym --next           # after this song, without a break (--queue: after all that was added)
tarab play Best --source "artist:Juno Reed"  # shown as what plays, instead of the playlist
tarab player queue              # what comes; also: jump 5, remove 3 4, move 7 8 2 (7 and 8 to 2), clear, undo

tarab search kettle on the hob  # title, artist, album, genre AND lyrics ("..." = phrase)
tarab search ketle              # No results for "ketle". Showing "kettle".
tarab search --group kettle     # songs, artists, albums and playlists by name, and lyrics
tarab search --in Gym --where jazz kettle   # only songs of a playlist, or that pass a filter
tarab list --where 'genre:rap plays:0'     # filter the library (or: list Liked --where ...)
tarab list Liked --sort artist             # or added, album, plays, year...; --reverse; the playlist stays as it is
tarab "list Liked | sort artist | play --start 5"  # play it in that order, from the 5th song
tarab show "harbour"            # tags, plays, playlists and lyrics of one song
tarab browse                    # fzf with preview; Tab selects several
```

The first `search` reads every file once; later ones only what changed.

`player` controls what Tarab started, else the player that plays (mpv, VLC, Audacious, cliamp;
`--player NAME` for others). An mpv you opened yourself needs the mpv-mpris plugin. The media keys of
the desktop control Tarab's mpv without it ([README](../README.md#media-keys)). Keys that always mean
tarab's own choice of the player, in i3 or Sway:

```
bindsym XF86AudioPlay exec --no-startup-id ~/.local/bin/tarab player toggle
bindsym XF86AudioNext exec --no-startup-id ~/.local/bin/tarab player next
bindsym XF86AudioPrev exec --no-startup-id ~/.local/bin/tarab player previous
bindsym $mod+F9 exec --no-startup-id ~/.local/bin/tarab player stop
```

Waybar, in `config` (add `"custom/tarab"` to a module list):

```json
"custom/tarab": {
  "exec": "tarab --json player | jq -r 'if .data.player then \"\\(.data.artist // \"\") \\(.data.title // \"\")\" else \"\" end'",
  "interval": 5, "escape": true, "on-click": "tarab player toggle"
}
```

### Filters

`genre:rap AND (plays>3 OR added<30) NOT artist:"Juno Reed"` — the same language works in
`list --where`, `browse --where`, pipelines and smart playlists (`where = "..."`). `AND` may be
left out. `:` contains · `=` `!=` whole value (one of its playlists or genres) · `~` regex (quote it) · `<` `<=` `>` `>=` numbers ·
a bare word matches artist, title, album, genre or filename (`jazz`). `tarab query` without arguments lists
all fields, e.g. `liked:yes`, `has_lyrics:yes`, `lyrics:"old friend"`, `script:arabic`, `last_played>90`, `synced:no`, `bitrate<192`.

### The language

`tarab` is a small language. A pipeline passes songs from a source through filters to actions:

```sh
tarab "recommend --genre synthwave --size 15 | add Liked"
tarab "list OldMix | where genre:pop plays:0 | remove from OldMix"
tarab "library | where script:arabic | sort plays | limit 50 | add Arabic"
tarab "add into Liked (recommend --artist 'Juno Reed')"          # nested form
tarab "search harbour | play"                              # or: play --background
tarab "remote ytmusic Liked | where genre:rap | add Rap"   # a playlist as it is on a service
tarab "library | where plays>=3 last_played>180 | sort plays | add Rediscover"   # forgotten favourites
tarab recommend --tag "late night" | tarab add -p Liked       # ordinary shell pipes
tarab browse | tarab remove -p Liked
```

After `from`, `library` and `history`, clauses need no `|`. Filter fields are options of every source:

```sh
tarab "from OldMix where artist:alpha order by title limit 1"
tarab "from library order by plays desc limit 50 | add Top"
tarab "list OldMix --genre pop --plays 0 | remove OldMix"
tarab list OldMix --genre pop                         # also on the command
tarab from "My Mix" where 'plays>3' limit 5           # without quoting everything
```

`;` separates statements, and every command is one. They run in order and stop at the first that fails:

```sh
tarab "sync spotify ; from library where added<7 | add New ; dedupe New"
tarab query --explain "from Liked where NOT genre:rap | add Calm"     # show how it is read, run nothing
```

The whole text is checked before anything runs, and a mistake is shown where it is:

```
ERROR: Unknown pipeline stage 'wher', did you mean 'where'? (known: ...)
  library | wher genre:rap | add Rap
            ^^^^
```

Put a name in quotes if it has spaces or is a clause word: `from "My Mix" "limit" limit 5`. In the
shell, put the whole text in quotes if it has `|`, `;`, `<`, `>` or parentheses. `tarab query` lists
all stages, clauses and fields; the grammar is in [SPEC.md](../SPEC.md).

---

## 4. Reshaping playlists

```sh
tarab merge Gym Party -p Combined --no-dupes       # combine
tarab dedupe Liked --keep first                    # drop repeats
tarab duplicates                                   # same song in several files? (preview)
tarab duplicates --merge                           # keep the best file, the others go to the trash
tarab shuffle Liked                                # in place
tarab shuffle Liked -o "Liked Shuffled"            # into another playlist
tarab slice Liked Chill --artist "Juno Reed" --random 25
tarab slice Liked Top50 --range 1:50
tarab slice Liked Fresh --exclude Party --sort duration --reverse

tarab playlist create "Road Trip"                  # an empty one
tarab playlist rename "Road Trip" Driving          # links, pins, undo history and players follow
tarab playlist delete Driving                      # `tarab undo Driving` brings it back
tarab playlist move Liked 12 13 --to 1             # positions as `tarab list Liked` shows them
tarab playlist move Liked 12 13 --into=Gym         # to another playlist; `tarab undo Liked Gym` takes it back
tarab playlist move Liked 12 13 --into=Gym --at 5  # to the fifth place there
tarab playlist pin Driving Liked                   # at the top of the window's sidebar; `unpin` takes them down
tarab playlist cover Driving --image car.jpg       # its own picture, only here; `--no-image`: those of the songs
tarab playlist sort Liked title                    # for good; `tarab undo Liked` brings the old order back
tarab playlist drop Liked 7                        # exactly this entry, even if the song is there twice
```

A playlist that comes from Spotify or YouTube Music returns under its old name at the next sync when
you rename or delete it only here; the renamed one stays and is yours. Rename it on the service too to
keep it in sync. Nothing is deleted on a service, and config.toml is not edited: Tarab warns when it
still uses the old name.

A picture of your own works for every playlist, also for smart, daily and synced ones. Tarab keeps a copy, so the
original may go, and never sends it to a service.

`duplicates --merge` updates every playlist and never deletes: the replaced files are in
`~/.local/state/tarab/trash/`. Live, remix and acoustic versions are kept apart. Install
`fpcalc` (package `chromaprint`) to compare the sound as well as names and length.

---

## 5. Syncing with services

```sh
tarab sync                      # every configured source (Spotify, YT Music)
tarab sync spotify              # = spotify-sync (the daily timer)
tarab -n sync                   # what it would download, add, remove and delete; changes nothing
tarab sync --playlist URL       # one Spotify playlist only
tarab sync --prune-orphans      # also delete songs no playlist uses
tarab doctor --only missing-songs  # what a sync could not download, why, and how to add it
tarab sync ytmusic --playlist "https://music.youtube.com/playlist?list=..."
tarab push ytmusic Liked Party  # local -> your YouTube Music account (Metrolist)
tarab push ytmusic --all --privacy UNLISTED   # for playlists that are new there (default: private)
tarab -n push ytmusic Liked     # which video each song is, and what it would add and remove there
tarab pull ytmusic Liked        # edits made on the phone -> local (also: subsonic, jellyfin)
tarab pull ytmusic --remove     # every playlist pushed or pulled before; drop what you removed there
```

A song that a sync cannot download is named each time, with a command that adds another video in its
place. Keep the artist and title in it: the next sync then knows the file. `sync --json` lists these
songs in `data.reports[].not_downloaded`:

```json
{"song": "Juno Reed - Harbour", "why": "spotDL found another one, which was not kept: 45 seconds longer",
 "url": "https://www.youtube.com/watch?v=...", "playlist": "Mix", "skipped": false,
 "command": "tarab add 'https://www.youtube.com/watch?v=...' '--artist=Juno Reed' --title=Harbour -p Mix",
 "artist": "Juno Reed", "title": "Harbour"}
```

`url` is the closest result, empty when there is none (`command` then has `LINK` in its place). `skipped`
is true when it was not tried now: it failed three times before (then it is tried once a week), or the
service has no link for it, as for a file of your own in a Spotify playlist.
`doctor --json` has the same, without `skipped`, as `song` in each finding of `missing-songs`; songs without
a link are not among them.

**Pulling.** `pull` adds the songs that are new on the service: missing ones are downloaded, and all
are pinned so the next Spotify sync keeps them. Songs you removed there are only listed; `--remove`
drops them here too. A song counts as removed only if the service showed it after an earlier push or
pull, so songs it never had are safe, and a first pull removes nothing. If the playlist cannot be
read completely, nothing changes. If videos became unreadable since, removals are held back (exit
code 1). One `undo` reverts a pull, pins included. Order is not compared,
and repeats count once. Use `-n` to preview.

`push` replaces the remote playlist: pull first if you edited it there. The same is true for sinks
that push automatically (`[sinks.ytmusic] enabled = true`...). A song that is still in a synced
Spotify playlist comes back with the next sync, even after `pull --remove`.

**Which video a song is.** `push` takes the address that yt-dlp or spotDL wrote into the file. For files from
elsewhere it searches, and takes a result only if title, artist and length are the same and none of the two is a live
version, remix or cover. A song without such a video is left out and named with the reason: better none than a wrong
one. Wrong matches of earlier versions are corrected by the next push.

The new songs are added before the old ones go. YouTube allows 5000 songs in one playlist, so when old and new ones
are more than that together, nothing is changed and `push` says so: delete the playlist there to push it anew.

`push --json` returns `service` and `results`, one for each playlist:

| Key | |
| --- | --- |
| `playlist`, `tracks` | its name, and how many songs it has here |
| `pushed`, `not_found`, `corrected` | how many songs went there (0 with `-n`), were left out, had a wrong video before |
| `confirmed` | whether YouTube shows what was pushed. `false`: not yet, the next push or pull looks again; no song is called missing for that. `null`: nothing was pushed |
| `in_order` | whether they have the same order there; `null` if not confirmed |
| `songs` | one for each song, in order: `file`, `label`, `video_id` (`null`: left out), `from` (`file`, `sync`, `search` or `null`), `was` (the wrong video that is corrected, or `null`), `problem` (a sentence, or "") |

What sync does: fetch → download missing (progress bar) → rebuild playlists in remote order
(+ your pins) → refresh players → rebuild smart playlists → tag genres of new downloads
(if `[tagging] auto_genres = true`). Songs that keep failing are retried weekly only.

Config: `[spotify] queries`, `ignore_playlists` · `[ytmusic] playlists = ["library", "PL..."]`.

---

## 6. Recommendations

```sh
tarab setup --genres Jazz Folk --artists "Mira Vale"   # what you like: a start without a single play
tarab recommend                                   # from that, and more and more from what you play
tarab recommend --from Liked --size 15             # print
tarab recommend --from-history --size 20 --save    # new playlist "Recommendation"
tarab recommend --seed "Juno Reed - Harbour" -p Party --at start
tarab recommend --genre synthwave --size 15        # also --tag "late night"
tarab recommend --artist "Juno Reed" -p Liked # the artist and similar ones
tarab recommend --refresh-cache                   # others than the last ones, for `tarab home`
tarab recommend last                              # the songs found last, again
tarab play --url URL --background                 # listen to one before you download it
tarab recommend dismiss URL                       # never again (restore URL: the reverse)
tarab recommend --daily                           # 20 songs in "<Weekday> Recommendation"; --if-due: once a day
tarab recommend days                              # these playlists: from when, and based on what
tarab recommend keep Monday --as "Calm week"      # make one an ordinary playlist: it and its songs stay
tarab config set recommend.daily_after delete     # songs of a day go when its playlist goes (default: keep)
tarab undo "Monday Recommendation"                # last week's playlist and its songs again
tarab undo --batch 20261221T050003123456Z         # one day exactly, beside the others (see `tarab activity`)
tarab timer enable daily --at 07:30               # make it every day; also: status, disable
```

What you like is `[recommend] genres` and `artists`, also in **Settings** and in the setup of the GUI. It stays on this
computer; YouTube Music is told only when you, or a setting that you turned on, ask for recommendations. The more
different songs you have played, the less it counts.

Nothing is deleted unless you choose it. With `daily_after = "delete"`, only songs that a daily playlist downloaded
itself go, when that playlist is replaced a week later or there are more than `daily_keep`. Songs that another
playlist has, that you like, listened to or play now stay (`daily_spare` changes the choice of the liked and the
played ones). What you listened to is known only while plays are counted (`tarab timer enable watch`): when nobody
counted, the songs of that day stay. The others can be brought back with `undo` for `daily_trash_days`. The days that are there when you
choose it are not touched, unless you run `tarab recommend days --include-earlier`. `daily_days` are the weekdays
with a playlist, and `daily_from` what they are based on: `["most played", "playlist:Rock", "artist:Juno Reed"]`.

For programs: `recommend --daily --json` has `"removed": [{"playlist", "songs", "stays": {file: reason}, "batch"}]` and
`"emptied": [file]`; `recommend keep` has `{"from", "playlist", "tracks"}`; `recommend days` has
`"goes_on": {playlist: date}`, when the songs of a day go if one is made on each chosen day, and `"saved"`, whether
today's was kept; `recommend days --include-earlier` has
`{"included", "unknown"}`; `undo` has `"songs_back": [file]`; and each row of `activity` has
`"removed": [{"playlist", "songs", "batch", "state"}]`. `undo --batch BATCH` brings exactly these songs back, also weeks
later, and changes no playlist that is there: the day comes back as "Recommendations DATE", with all songs that it had
when it went (`"whole": true`; a batch of an older Tarab only knows its own songs). `state` says whether that is
possible now: `trash` (it can come back), `back` (it is in the library), `gone` (deleted for good) or empty (not known).

---

## 7. Other players and files

```sh
tarab players                   # which players are kept in sync (on/off)
tarab players sync              # push everything to every enabled player now
tarab players sync --only folder
tarab refresh                   # make cliamp / MPD reload

tarab export Liked -f xspf -o ~/Desktop      # for VLC / Strawberry
tarab export --all -f m3u8 -o /media/phone/Music --absolute
tarab export Liked -f csv -o -               # to stdout
tarab import mix.xspf -p "Party"             # m3u, m3u8, pls, xspf, jspf, csv
tarab import exportify.csv --no-download     # only use what you already have
tarab import ~/Downloads/*.mp3               # copy audio files into the library (-p NAME: and into a playlist)
```

Enable more players in config (`[sinks.<name>] enabled = true`): `cmus`, `audacious`,
`folder` (any format to a folder), `device` (Syncthing phone folder with audio),
`subsonic` (Navidrome), `jellyfin`, `ytmusic` (auto-push). See `tarab/config.example.toml`.

**Smaller files for the phone or an old car stereo:** add `transcode = "opus 128k"` (or
`"mp3 320k"`) under `[sinks.device]`, then run `tarab players sync --only device`. The first run
takes a while (about 3 s per song and CPU core) and can be stopped and continued; later runs only
convert new or changed songs. Your library files are not touched. Edits with `--no-refresh` leave
the conversion for the next `tarab refresh`.

The folder may have songs of its own, such as a stick that you used before: Tarab deletes only what it put there.

### Your songs on the phone

Your songs, playlists, covers and lyrics in a music app on the phone, straight from this computer. What you like or
play there is liked and counted here. It is off until you turn it on:

```sh
tarab phone on          # the system keeps the server running
tarab phone password    # makes a new password and shows it: type it into the app
tarab phone status      # address, user, and when an app was here last
tarab phone off
```

In the GUI all of this is in Settings, Phone.

**It was tried with Tempus on a real Android phone in the network at home**, not through Tailscale yet, and not with an
iPhone. In detail, Tempus 4.35.0 was tried in an Android emulator: it logged in, showed the songs, covers and playlists,
played a song with a jump in it to its end and went on to the next one, and the like and the play arrived here. For
Amperfy and Subtracks only the requests that they send were tried, taken from their sources.

| App | Phone | To know |
| --- | --- | --- |
| [Tempus](https://github.com/eddyizm/tempus) | Android | |
| [Amperfy](https://github.com/BLeeEZ/amperfy) | iPhone | It asks for MP3. If you have songs in other formats, set the format for streaming to Raw or Original |
| [Subtracks](https://github.com/austinried/subtracks) | Android | |

Other apps for Subsonic or Navidrome may work, if they can log in with a token.

**The way to the phone, with Tailscale (the default).** The server answers only this computer itself.
[Tailscale](https://tailscale.com) joins your own devices to a network of their own and brings it to the phone:
encrypted, also away from home, and without an open port in your router.

1. Install Tailscale on this computer and on the phone, and log in on both with the same account.
2. On this computer: `tailscale serve --bg 8766`. The first time it asks to turn on HTTPS for your devices.
3. It prints an address like `https://my-pc.my-tailnet.ts.net`. That is the address for the app, with the user and the
   password of `tarab phone`.

`tailscale serve status` shows it, `tailscale serve reset` ends all that it shares. For personal use, Tailscale is
"Free forever", for up to 6 users ([its prices](https://tailscale.com/pricing), read on 2026-12-24). With HTTPS, the
name of your computer stands in a [public list](https://tailscale.com/kb/1153/enabling-https), so do not call it
something that nobody should know. Whoever you share this computer with in Tailscale can reach the server too, and
needs the password.

Use `tailscale serve`, never `tailscale funnel`: that opens the address to the whole internet. Tarab refuses what
comes in that way, but cannot see it when Funnel is set to pass on plain TCP.

**The way to the phone, in the network at home.** `tarab config set phone.reach home`, and `tarab phone status`
shows the address. This way is not encrypted: choose it only at home. In a network that is not yours, somebody can
overhear the login and use it again.

- Windows asks about its firewall at the first start. Allow private networks only. Tarab changes no firewall itself.
- Linux: if you have a firewall, open the port 8766 for your network at home.
- Devices with an address of the internet are never answered, whatever your router lets through.
- In the app, use the address, or a name that your network gives, such as `my-pc.local`. A name from the internet that
  leads here is refused, since a web page could use one too.

**What to know**

- This computer has to be on and awake. On Linux the server also ends when you log out; `loginctl enable-linger` keeps
  it going.
- Songs go out as they are, whatever format an app asks for.
- Playlists cannot be changed on the phone, and only songs can be liked, not albums or artists.
- While a sync runs here, a like can be refused. Try again when it is over.
- A song counts once, also when the app tells it twice, or later because there was no connection.
- Linked songs (`library add --link`) play too.
- After 5 wrong logins in 20 seconds, the app has to wait a moment. Through Tailscale all devices count together.
- A new password takes the place of the old one, so every app needs the new one. Tarab keeps it readably in
  `secrets.toml`, since the login of these apps needs that: use it for nothing else.
- Android can stop an app that plays with the screen off. Tempus asks about that at its first start: let it turn off
  the battery saving for itself.
- Where the system cannot run it (Linux without systemd), `tarab phone serve` answers as long as it runs.

---

## 8. Smart playlists

```toml
[smart."On Repeat"]
played_min = 3
played_within_days = 30
sort = "plays"
limit = 50

[smart."Fresh & Unplayed"]
never_played = true
added_within_days = 14
sort = "added"

[smart."Chill Rock"]
genre = ["rock", "indie"]
duration_max = 300
not_in_playlist = ["Gym"]
```

```sh
tarab smart                     # list rules
tarab smart preview "On Repeat" # show without writing
tarab smart refresh             # write them (also automatic after sync/scrobble)
tarab smart starters            # ready-made rules, with the command that saves each
tarab smart save "Rap Mix" --rule '{"genre": ["rap"], "sort": "plays", "limit": 50}'
                                   # --overwrite: may replace a playlist without a rule
tarab smart delete "Rap Mix" --playlist   # the rule and its playlist
```

`artist`, `title` and `genre` look into the tags, `artist` and `title` into the file name too; accents do not matter
for `artist` and `genre`. A rule may use the playlist of another one: that one is filled first. A rule that names a
playlist that is gone, such as one you renamed, is not filled again until you correct it; Tarab says so.

Filters: `source`, `artist`, `title` (regex), `genre`, `year_min/max`, `duration_min/max`,
`in_playlist`, `not_in_playlist`, `played_min/max`, `played_within_days`, `never_played`,
`added_within_days`, `where` (see Filters in section 3). Sort: `plays`, `last_played`, `added`, `artist`, `title`, `duration`,
`year`, `random` (+ `reverse`, `limit`).

---

## 9. Tags, history, scrobbling

```sh
tarab tag genres -n             # preview genres (MusicBrainz, then Last.fm)
tarab tag genres                # write them into the files
tarab tag genres --overwrite --max 3
tarab tag clean -n              # "(Official Video)" out of the tags, missing album/year in
tarab tag cover                 # embed missing cover art (Cover Art Archive)
tarab tag gain                  # ReplayGain: same volume for every song (needs ffmpeg)
tarab tag edit "Ann - Song.mp3" --artist Ann --artist Ben --year 2016 --album ""   # what you say about one song
tarab undo --tags "Ann - Song.mp3"                                                 # as it was before (again: redo)
tarab "list Liked | tag gain"   # only these songs
tarab history --source lastfm
tarab stats --source listenbrainz
tarab scrobble                  # cliamp plays -> ListenBrainz / Last.fm
tarab watch                     # live: mpv, VLC, Audacious and cliamp (runs until stopped)
tarab timer enable watch        # the same all the time, by systemd; also: status, disable
tarab history --source mpris    # what `watch` recorded
tarab history import my_spotify_data.zip   # plays of earlier years, from Spotify
```

These never rename files and keep lyrics, other tags and the "added" date. `clean` and `cover` ask
MusicBrainz once per second, so the first run over a big library takes a while; it can be
stopped and repeated. Turn on ReplayGain in the player (mpv: `replaygain=track`).

Scrobble every 30 min:

```sh
cp ~/.local/share/musicctl/contrib/systemd/tarab-scrobble.* ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now tarab-scrobble.timer
```

Or scrobble live (a song counts after half of it or 4 minutes of listening):

```sh
tarab timer enable watch
```

A `tarab watch` that runs already goes on, and the service takes over when it ends: nothing is counted
twice. It can run next to the timer: nothing is sent twice either. mpv needs the mpv-mpris plugin, unless
tarab started it. Choose players with `[watch] players = ["mpv", "vlc"]`. Turn off a player's own
scrobbling plugin first.

### Which plays count

Statistics, recommendations, Home and smart playlists use every play on this computer: those of cliamp, those
that `watch` counted, those heard on the phone, and imported ones. A listen that two of them know counts once, and a song of cliamp that
was skipped within 30 seconds does not count. For the plays of one player only, set `[history] source = "mpris"`
(or `cliamp`, `phone`, `imported`, `lastfm`, `listenbrainz`), or `history = "mpris"` in a smart playlist.

cliamp keeps each song only once, with the last time, and only 200 of them. Tarab copies what is new there
whenever it reads it. Songs that you play again and again are only all counted while `watch` runs, so turn it on.

### Earlier years, from Spotify

1. On [spotify.com/account/privacy](https://www.spotify.com/account/privacy), ask for the “Extended streaming
   history” (not the “Account data”). Spotify sends a link by mail, within 30 days.
2. `tarab history import my_spotify_data.zip`, or the JSON files from it. `-n` only shows how many are new.

Songs heard for at least 30 seconds are taken, and a second import adds nothing. The files also have your
address, country and devices: Tarab does not keep them. Imported plays are never sent to other services.

### Your year in music

```sh
tarab wrapped                       # this year, as far as it has come
tarab wrapped 2025 --only artists,clock
tarab wrapped --save                # the playlist "Top Songs 2026"; again: brings it up to date
tarab wrapped --json
```

It is made on this computer, from the plays described above. What was not recorded is not guessed: it says since
when there are plays and how much of the time is estimated. A chapter with too little to tell is left out.

In the window it is **Your year**, a button in Statistics, and on Home a card in December and January. One chapter
fills the page; the arrow keys, the dots and the buttons below lead through them. Each can be saved as a picture. After
the last one, **Earlier years** takes the file from Spotify.

For programs, `data` of `--json` is:

| Key | |
| --- | --- |
| `year`, `years` | the year, and all years that have plays |
| `complete` | false while the year goes on |
| `first`, `last` | time of the first and the last play of the year, local with offset; `null` without plays |
| `estimated` | the part of the time heard that is estimated, 0 to 1 |
| `note` | since when plays are known, or why there is nothing ("" otherwise) |
| `chapters` | a list, in the order to show them |
| `saved` | with `--save`: `playlist`, `songs`, `missing` (not in the library), `refreshed`; else `null` |

A chapter has `id`, `title`, `headline` (one sentence for a large card), `data`, `files` (songs in `Tracks/` whose
covers fit, the best first; may be empty) and `note` (what is estimated or not known, or ""). Skip an `id` that you
do not know. Rows in `data` have `plays`, `seconds` and `file`, a song in `Tracks/` or `null`:

- **song**: also `artist`, `title`. Without a `file` it is not in the library.
- **artist**: also `name`, **album**: also `name` and `artist`. With a `file`, `tarab artist NAME` and
  `tarab album NAME --artist ARTIST` find them; without one the library has nothing of them.

| `id` | `data` |
| --- | --- |
| `time` | `plays`, `seconds`, `days` (with music); `before`: the same and `year` for the same part of the year before, or `null` |
| `first` | `artist`, `title`, `file`, `played_at` |
| `songs` | `different` (how many), `top`: up to 100 songs; a card shows the first 5 |
| `artists` | `different`, `top`: 5 artists, also with `first_played` (ever) and `month` (their best one, 1 to 12) |
| `albums` | `different`, `top`: 5 albums |
| `genres` | `different`, `top`: 5 rows with `name` |
| `playlists` | `different`, `top`: 5 rows with `name` and `exists` (false: it was deleted) |
| `discoveries` | `new_songs`, `new_artists` (how many), `share_of_songs`, `share_of_artists` (0 to 1), `songs`, `artists`: 5 each |
| `loyal` | `years` (compared), `always`: 5 artists played in each of them, `comebacks`: 5 artists with `silent_days` and `back_on` |
| `day` | `day` (date), `plays`, `seconds`, `top`: 5 songs of that day |
| `repeat` | a song with `plays` and `day`; `at_least`: there may have been more |
| `clock` | `hours`: plays of each hour, `weekdays`: from Monday; `hour` and `weekday` with the most, `habit` (text) |
| `streak` | `days`, `from`, `to` |
| `months` | `months`: for each with plays `month`, `plays`, `seconds`, `artist` (or `null`), `song` |
| `decades` | `decades`: rows with `decade` (1990), oldest first; `age` (for fun), from the music of the years `from` to `to` |

---

## 9b. Synced lyrics (word by word, Arabic right-to-left)

```sh
tarab lyrics fix        # embed timed lyrics, fetch missing lines + word timing (once)
tarab lyrics fix "Harbour"   # only this song, also when nothing was found for it lately
tarab lyrics plugin     # install the cliamp "Lyrics" visualizer, then in cliamp: v (V = fullscreen)
tarab lyrics            # same view in its own terminal (q quits, +/- fix timing)
tarab lyrics check      # counts: ready / fixable / machine / plain / missing
tarab lyrics read "Harbour"    # the lyrics, and who they are from
```

- **Alt+y** shows/hides a floating lyrics window (i3 scratchpad: it keeps running while hidden, so it reappears instantly; `q` inside quits).
- Words light up as they are sung; songs without word timing get an estimated sweep.
- Arabic is joined and right-to-left in both views (the sweep goes right to left). The plugin of cliamp 3 cannot see which terminal it runs in, so tell it under `[plugins.lyrics]` in cliamp's config: `rtl = "kitty"` in kitty (which shapes Arabic itself), `rtl = false` in Konsole and other terminals with full bidi; the default, `"visual"`, suits Alacritty. The plugin of cliamp 2 finds kitty by itself.
- After updating Tarab, run `tarab lyrics plugin` again and restart cliamp.
- New downloads get all of this automatically after each sync.

### Correct or remove lyrics

```sh
tarab lyrics edit "Harbour" --from harbour.lrc   # your version: a .lrc, or a text without times
tarab lyrics remove "Harbour"                    # the song stays
tarab undo --lyrics "Juno Reed - Harbour.mp3"    # as it was before (again: redo)
```

In the GUI it is **Edit lyrics…**, in the menu of a song and on Now playing. It does not matter who the lyrics were from. What you edited is never overwritten, and what you removed stays away
until you take it back or look for the lyrics of this one song again (`tarab lyrics fix "Harbour"`).

Lyrics that light up word by word still do after a correction. **Times of the words** in the dialog shows the time of
each word, such as `[00:12.00] <00:12.00>One <00:12.50>more`, to change them by hand or by ear. In a terminal, they are
`text_with_words` of `tarab --json lyrics read "Harbour"`, and `tarab lyrics edit "Harbour" --text …` takes them back.

### No lyrics anywhere? Speech-to-text

Install [whisper.cpp](https://github.com/ggml-org/whisper.cpp), download a
[model](https://huggingface.co/ggerganov/whisper.cpp) and set `whisper_model` under `[lyrics]` in the config. Then:

```sh
tarab lyrics transcribe "harbour" --language en          # one song (leave --language out to detect it)
tarab list Liked --where has_lyrics:no | tarab lyrics transcribe
```

- It only runs when you ask, at low priority, and takes about a minute or more per song (much longer on a busy machine).
- The result is a guess. With the small `base` model only about half of the words of a clear English
  song were right, and almost none of an Egyptian Arabic one: use `small` or larger, above all for Arabic.
- Real lyrics are never overwritten, and `lyrics fix` replaces a guess when it finds real ones.
- To let Whisper try again: `tarab lyrics transcribe "harbour" --force --no-fetch`. It only replaces its own lyrics,
  and `tarab undo --lyrics FILE` brings the ones before back. In the GUI: **Edit lyrics…**, then **Write down again…**.
- After correcting a `.lrc` in an editor, delete its first line (`[by:Tarab speech-to-text...]`) so it counts as yours,
  or save it with `tarab lyrics edit`, which does that.

## 10. Maintenance

```sh
tarab doctor                    # broken entries, links, duplicates, stale pins, open secrets...
tarab doctor --fix              # repair what is safe (undoable)
tarab doctor --set-aside        # go on without damaged files of Tarab (it says what is lost, and asks)
tarab doctor --list             # available checks
spotify-sync --status              # library + timer status
journalctl --user -u spotify-sync -n 50
tail -f ~/.local/state/tarab/sync.log
```

### A new version of Tarab

```sh
tarab update                    # looks, shows what is new, asks, and puts it in place
tarab update check              # only looks
tarab update skip 0.5.0         # no more word about this version; `update` still offers it
tarab config set update.mode auto   # or ask (default), or off
```

- `ask`: the GUI looks once a day while it is open, and says so when there is a newer version.
- `auto`: the system runs Tarab once a day, which updates itself, but never while the GUI is open, music plays or
  Tarab has something else to do. `tarab timer status update` says when it runs next.
  An update that does not work is tried again three times within about two weeks, then only when you ask for it or
  when there is a newer version.
- `off`: Tarab asks GitHub only when you do.

GitHub is asked for the newest release and its files, and is told nothing about you or your music. Each file is compared
with two checksums before it is used. Songs, playlists, settings, themes and logins are not touched.

The command and the GUI are always of the same version. If only the GUI is older than the newest release, as after a
`git pull` in a clone, `tarab update` and the GUI offer the update too, and it replaces the GUI alone (on Windows the
installer replaces both). The new one is made and tried beside the old one first; if
anything fails, or the computer goes off meanwhile, the old version is there as before. Then `tarab update check` says
why. What runs all the time, such as counting what you play, starts again with the new version.

| Installed | What an update does |
| --- | --- |
| By the installer of Windows | runs the installer of the new version, without questions |
| With uv, from a release | installs the new one with uv, with the same extra packages and Python, and the GUI if you have it |
| From a clone (`uv tool install -e .`) | `git fetch`, and forward to the release, only on `main` and only when nothing there is yours alone: no changed files, and no commits that GitHub does not have. Hooks of the clone do not run. Then the GUI if you have it |
| Otherwise, such as with pip | nothing: update it the same way |

### From musicctl to Tarab

Tarab was called `musicctl` until 0.4.2. An update moves nothing and forgets nothing:

| What you have | After the update |
|---|---|
| the command `musicctl`, the program `musicctl-gui` | both still start Tarab, beside `tarab` and `tarab-gui` |
| `~/.config/musicctl`, `~/.local/state/musicctl` (Windows: `%APPDATA%\musicctl`, `%LOCALAPPDATA%\musicctl`) | stay in use. This guide says `tarab` for them |
| `~/Music/musicctl` | stays your library; `tarab library move FOLDER` takes it elsewhere |
| timers and services `musicctl-*` | go on. One gets its new name when you turn it off and on: `tarab timer disable watch`, `tarab timer enable watch` |
| variables such as `MUSICCTL_LASTFM_API_KEY` | count where the one with `TARAB_` is not set |
| the theme `musicctl` | is called Tarab |
| apps on the phone that log in as `musicctl` | go on, unless you chose another user |
| your own plugins | go on: `import musicctl` is `import tarab` |

To have the folders under the new name as well, turn the timers off, close Tarab, let no music play, and rename both:
`mv ~/.config/musicctl ~/.config/tarab` and `mv ~/.local/state/musicctl ~/.local/state/tarab`. The one with the name
`tarab` counts as soon as it is there. If `config.toml` names one of them, as in `state_dir`, change it there too.

What you may have to change yourself: players on the media bus are called `tarab` now (`playerctl -p tarab`), and links
to files of `contrib/` lead to files that have `tarab` in their names. uv and pip still know the package as `musicctl`.

### The folders of the library

```sh
tarab library                          # where songs and playlists are, how large, what is wrong
tarab library use /mnt/disk/Music      # another library, or an empty folder; the present one stays as it is
tarab library empty-trash               # delete for good what went with a daily playlist or as a duplicate (it asks)
tarab library keep                      # an empty folder is taken for the place of a missing disk: it is the right one
tarab -n library move /mnt/big/Music   # what a move would do
tarab library move /mnt/big/Music      # songs and playlists go there
tarab library add ~/Albums             # songs from a folder and those inside it: copied
tarab library add ~/Albums --move      # ... and deleted there
tarab library add ~/Albums --link      # ... or left there, and used from there
```

**Moving** never leaves you without a library. On the same drive the songs only get another place. To another drive
each file is copied, read back and compared. Then the config changes, players learn the new place, and the old files
are deleted: only those whose copy was compared and that did not change since. Everything else in the old folders
stays, and is named. "Date added" and the links between playlists and songs stay as they are.

- Ctrl+C, no space, a disk pulled out: the library in use is still complete, and the same command goes on where it
  stopped. `tarab library move --give-up` forgets the move instead and deletes nothing.
- An old file that another program has open (Windows does not delete it then) stays for the moment, and is named:
  the library has moved all the same, and the same command deletes the file later.
- FAT and exFAT have no links: there the playlists work, but their folders are empty (`sync.link_mode` becomes
  `m3u`). A drive that does not take some of the names is refused before anything is copied.
- On drives without hard links (FAT, exFAT, some network drives), a finished download can replace a file of the
  same name that somebody puts there at the very same moment. A file that was there before is never replaced.
- Music that Tarab plays is stopped; `tarab play --resume` goes on. Players that you started yourself, and
  the `music_directory` of MPD, you have to tell yourself.

**Adding** names songs after their tags, leaves out those that the library has already, and takes lyrics files
(`.lrc`) along. With `--move` the files in the old folder are deleted
at the end, together. A file that was left out stays where it is, unless it is the very same file.
If you delete or move files that you added with `--link` from another drive, they are missing in the library.
`tarab doctor` names them.

### Backup, restore, moving to another computer

```sh
tarab backup                    # tarab-backup-<time>.zip here: playlists, pins, state, themes, lyrics, config
tarab backup -o /media/usb --audio    # also the songs
tarab -n restore FILE.zip       # check a backup and show what would change
tarab restore FILE.zip          # playlists and songs you added since stay
tarab restore FILE.zip --with-paths   # your own backup: also its folders, addresses of servers and programs
```

Passwords and logins are never in a backup: on a new computer, repeat the logins from section 0.
Without `--audio`, copy your `Tracks/` folder over yourself **before** running `doctor --fix` there
(it removes playlist entries without a file). Every restore first saves the current state in
`~/.local/state/tarab/backups/`; restore that file to go back. Delete old ones when you like.

Timers: `spotify-sync.timer` (daily sync), `tarab-daily-recommend.timer`, optional
`tarab-scrobble.timer`, optional `tarab-watch.service` — `systemctl --user list-timers`.

---

## 10b. Desktop window

`gui/` holds a native window for everything in this guide: playlists, playing with synced lyrics,
recommendations, queries, sync, maintenance and settings.
Build and use it as described in [gui/README.md](../gui/README.md).

### Updates in the GUI

Settings → Updates shows your version, looks for a newer one, and has the choice what Tarab does by itself:

- **Check and ask me**: looks once a day while the GUI is open, and a message says when there is a newer version. “See”
  asks what to do, and has what is new for who wants to read it first. **Update now** gets it, closes the GUI and opens
  it again. **Later** asks again the next day.
  **Skip this version** says nothing more about this one; Settings still offers it.
- **Update by itself**: gets it too, and puts it in place when you close the GUI, unless music plays or something else
  runs. “Restart now” in the message does it at once.
- **Only when I look**: asks GitHub only when you press “Check for updates”.

Music that plays goes on during an update, and it waits for a sync, a download or a change. If an update does not work,
the version that you had opens and says why, with “Try again”.

The first time that a new version opens, it shows what is new in it. “What is new in this version” in Settings → Updates shows that
again. To have it, the GUI may ask GitHub once, but not with “Only when I look”.

---

## 10c. The look of the GUI

Settings → Appearance has a card for each theme, and a click turns it on. The same in a terminal:

```sh
tarab theme                                # all, which one is on (*), and what is hard to read
tarab theme use "Paper"
tarab undo --theme                         # the one from before
tarab config set gui.brightness dark       # or light, or desktop: as the desktop is
tarab config set gui.accent "#1a7f5a"      # or cover: that of the cover that plays; or theme: as the theme says
```

There are quiet and colourful ones, light, dark and pink, among them palettes that many people know from their editor,
with their authors in [LICENCES.md](../tarab/themes/ready/LICENCES.md). One that is light and dark follows the
desktop; `--brightness` chooses a side:

```sh
tarab theme use "Paper" --brightness dark
```

These stay as they are. A copy is yours:

```sh
tarab theme save "Night" --from "Black" --set corners=0 --set dark.text=#e0d8c8 --use
tarab theme save "Night" --set row_height=28     # change it later
tarab theme check "Night"                        # what is hard to read, and what is drawn instead
tarab theme save "Night" --readable              # write that into the file too
tarab theme rename "Night" "Evening"
tarab theme delete "Evening"
```

**What is hard to see is corrected.** Where a theme makes texts, borders, the ring of the keyboard, selected rows,
the open page in the sidebar or the empty part of the bars of the player hard to see, Tarab draws those colours a
little lighter or darker, just as far as needed, and says which. The file stays as it is. To have your colours all the same, use “Keep my colours” in the GUI, or:

```sh
tarab theme use "Night" --keep-colours       # and it says what stays hard to see
tarab theme use "Night" --correct-colours    # the other way round
```

If you cannot read the GUI at all, press Ctrl+Shift+T there or run `tarab theme use Tarab`.

**The font** is a setting and no part of a theme. Settings → Appearance has one for all texts and one for titles, with every
installed font that can write Latin letters, and shows how it looks. The same in a terminal:

```sh
tarab config options font                  # the fonts that you can choose
tarab config set gui.font "Noto Sans"
tarab config set gui.title_font "Noto Serif"
tarab config unset gui.font                # the usual one
```

It holds from the next start of the GUI on; “Restart now” is beside the choice, and the music goes on meanwhile. Letters that a font
does not have, such as Arabic or Japanese ones, come from the usual fonts. So do all letters when the font is damaged or not
installed any more, and the page says so. Ctrl+Shift+T brings the usual font back too, like
`tarab theme use tarab --usual-fonts`.

**To share a theme**, and to use one from somebody else:

```sh
tarab theme export "Night"                 # Night.toml here; -o for another place
tarab theme import Night.toml              # does not turn it on; --name "Other" if there is one of that name
```

A theme has only colours, numbers and choices. Whatever else is in such a file is left out and named, so it can do no
harm. In the GUI, drop the file on it.

**As a file.** Your themes are in `~/.config/tarab/themes/`, one `NAME.toml` for each, and you can write them by
hand. Say only what is to be another one than in the usual look. Colours stand under `[light]` and `[dark]`, the rest above
them:

```toml
corners = 0
sides = "dark"

[dark]
background = "#101418"
accent = "cover"
```

| Field | What it is | What it can be |
| --- | --- | --- |
| `sides` | It is for | `both`, `light`, `dark` |
| `background` | Page | a colour like `#1a2b3c` |
| `surface` | Cards and fields | a colour like `#1a2b3c` |
| `shelf` | Sidebar and player bar | a colour like `#1a2b3c` |
| `text` | Text | a colour like `#1a2b3c` |
| `quiet_text` | Quiet text | a colour like `#1a2b3c` |
| `accent` | Accent | a colour, or `cover`: that of the cover that plays |
| `error` | Errors | a colour like `#1a2b3c` |
| `muted` | Under the pointer | a colour like `#1a2b3c` |
| `button` | Plain buttons | a colour like `#1a2b3c` |
| `border` | Borders | a colour like `#1a2b3c` |
| `strong_border` | Strong borders | a colour like `#1a2b3c` |
| `success` | Signs that something worked | a colour like `#1a2b3c` |
| `warning` | Signs of warnings | a colour like `#1a2b3c` |
| `hint` | Hints | a colour like `#1a2b3c` |
| `hint_text` | Text of hints | a colour like `#1a2b3c` |
| `now_playing` | Now playing | `cover`, `plain` |
| `corners` | Roundness of corners | 0 to 16 |
| `row_height` | Height of rows | 24 to 48 |
| `control_height` | Height of buttons and fields | 28 to 44 |
| `text_size` | Size of text | 12 to 18 |
| `motion` | Motion | `normal`, `less`, `none` |

A file with a mistake is not used: the usual look is on instead, and the GUI and `tarab theme` say which field it is.

---

## 11. Scripting

```sh
tarab --json list | jq -r '.data[] | "\(.name)\t\(.tracks)"'
tarab --json diff Liked Party | jq '.data.only_first | length'
tarab --json sync | jq '.ok'
for pl in $(tarab list --names); do tarab dedupe "$pl"; done   # names without spaces
tarab list --names | while read -r pl; do tarab export "$pl" -f xspf -o out/; done
```

For many quick calls (status bars, a GUI), keep the library in memory instead of starting Tarab
each time. Protocol: `tarab serve` in SPEC.md.

```sh
tarab activity                  # what Tarab did, from the app, the terminal and timers
                                   # a sync or pull that only misses songs is "done": it says how many are missing
tarab cover -- 'Artist - Title.mp3'   # its album art as an image file
tarab serve &                   # JSON-RPC on 127.0.0.1:8765
S=~/.local/state/tarab/serve.json
curl -s "$(jq -r .url $S)" -H "Authorization: Bearer $(jq -r .token $S)" -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"query","params":{"pipeline":"search harbour | limit 5"}}' | jq .result.data.tracks
```

Long work runs as a job: `start` returns its number and its id in `activity` at once, and the event stream shows progress,
messages, the result, and every change of your playlists, whoever makes it.

```sh
T="Authorization: Bearer $(jq -r .token $S)"; U=$(jq -r .url $S)
curl -N -H "$T" "${U}events" &     # data: {"type": "progress", "job": 1, "done": 3, "total": 12, "message": "..."}
rpc() { curl -s "$U" -H "$T" -H 'Content-Type: application/json' -d "{\"jsonrpc\":\"2.0\",\"id\":1,$1}"; }
rpc '"method":"start","params":{"args":["tag","gain"]}'     # {"job": 1, "entry": "5f0c…"}
rpc '"method":"cancel","params":{"job":1}'
```

A short change that waits, as while a sync uses the library, can be cancelled too, if it was sent with a name of your
choice. It is made completely or not at all; its own answer says which. A login, a timer and an export do not wait for the
library, so they are always finished.

```sh
rpc '"method":"command","params":{"args":["shuffle","Gym"],"request":"mine-1"}' &
rpc '"method":"cancel_request","params":{"request":"mine-1"}'     # {"request": "mine-1", "cancelled": true}
```

---

### The setup, for programs

`tarab setup --json` only looks. Each answer is an option, sent on its own or with others, and every call returns
the whole state again, except for the first two:

| Option | |
| --- | --- |
| `--programs` | which programs are there: a list with `name`, `title` (as people write it), `state` (`installed`, `needed`, `impossible`), `text`, `steps` (the commands) and `brings` (what comes with it) |
| `--install PROGRAM...` | installs them, with progress; can be cancelled: a list with `name` and `problem` ("" when it is there now) |
| `--folder FOLDER` | where the music goes; it is made if it is not there |
| `--look FOLDER` | only counts the songs in it and inside it: `looked` |
| `--add FOLDER [--how copy\|move\|link]` | adds them, with progress; can be cancelled: `added` |
| `--genres [NAME...]`, `--artists [NAME...]` | what the user likes, in place of the names before; without a name: nothing |
| `--find-artist NAME` | asks YouTube Music, which is told the name, for artists: `found_artists` |
| `--count-plays`, `--daily`, `--recommendations` with `on\|off` | the three choices |

`data` is:

| Key | |
| --- | --- |
| `needed` | nobody has chosen a folder yet, and there are no songs: show the setup |
| `library` | `songs` and `playlists`, each with `path`, `exists`, `items`, `size`, `free` (bytes) and `problem` ("" or a sentence, such as that its disk is missing: then do not offer an empty library in its place) |
| `suggested` | `folder` and its `free` bytes |
| `found` | folders that may have songs already, each with `folder`, `songs`, `size` |
| `programs` | each with `name`, `title` (as people write it), `found`, `purpose` (after "for"), `steps` (the commands for this computer, one after the other and each in a new terminal; often one, such as two when `uv` has to come before spotDL), `installs` (whether `--install` can do that: no password is asked for), `update` (`null` when it need not be offered, else the command that updates it the way it was installed, or "" when that is not known) and `page` (a web page, for when there is none). Ask again to check again |
| `logins` | each with `service`, `state` (`connected`, `expired`, `disconnected`, `unconfigured`), `account`, `detail`; log in with `tarab auth SERVICE` |
| `choices` | each with `name`, `question`, `sends` (what is sent where), `on` (`null`: never decided) and `problem` (why it cannot be had here, or "") |
| `taste` | what the user likes: `genres` and `artists`; to choose from, `known_genres` and `known_artists`, those of the library first |
| `found_artists` | up to 6 names, or `null` when nobody asked |
| `looked` | `folder`, `songs`, `size`, or `null` |
| `added` | `found`, `size`, `added`, `lyrics`, `doubles` and `failed` (lists of files), or `null` |

`tarab library --json` has `songs` and `playlists` as above, and `unfinished_move`: `null`, or `folder` and
`in_use` (whether the new place is used already, so that only old files are left to delete). `library move` returns
`tracks`, `playlists`, `songs`, `lists`, `size`, `linked` (nothing had to be copied), `left` (what stays in the old
folders) and `notes` (sentences for the user); with `-n` the same before anything happens. `library add` returns
the same as `added`.

### What a message leads to, for programs

A text of Tarab never tells the user to run a command. What helps is an *action* beside it: a name that is always
the same. In a terminal its command is on the line after the text; a program has a button for it.

```json
{"ok": false, "command": "push", "data": null,
 "error": {"type": "TarabError", "message": "You are not logged in to YouTube Music.", "exit_code": 1,
           "action": "login_ytmusic"},
 "meta": {"version": "0.5.1", "dry_run": false, "warnings": [], "actions": [], "needs": ""}}
```

- `error.action` is what the error leads to, or `""`.
- `error.detail` is only there when the config file cannot be read: the words of the parser.
- `error.setting` is only there when a value in the config file is wrong: its key, such as `phone.port`.
- `error.folder` is only there when a file is damaged, or cannot be read or written: where it is. Only the user can
  change that.
- `meta.actions` are what the `warnings` lead to, each once, in their order.
- `meta.needs` is the name of a program that is missing, or `""`: `setup --install NAME` installs it, and then the same
  command can run again as it is, and does nothing twice.
- In `data`, `action` is beside the text that it belongs to: in each of the `findings` of `doctor` (`message`), in each
  login of `auth status` and of `setup` (`detail`), in `wrapped` (`note`), in each run
  of `activity` and of its events (`error`), and in the settings below (`help`, `danger`).

| Action | What it is for |
| --- | --- |
| `undo` | take back the last change of a playlist |
| `versions` | show the older versions of a playlist |
| `preview_sync` | what a sync would change |
| `prune_orphans` | what a sync would change that also deletes songs in no playlist |
| `move_library` | move the folders with what is in them |
| `show_library` | the folders of the library, and a move that has not ended: go on with it, or give it up |
| `connect_disk` | a folder of the library is missing: connect its disk and look again, or see the folders |
| `keep_library` | a folder of the library is empty and not the one from before, as when its disk is not connected: connect it and look again, or begin with the empty folder |
| `full_disk` | the disk is full: what the songs and the trash take, and how much is free |
| `add_songs` | add the songs of a folder |
| `add_song` | add one song |
| `login_spotify`, `login_ytmusic`, `login_lastfm` | log in to this service |
| `accounts` | the logins: which there are, and which work |
| `install_programs` | which programs are missing, and how to get them |
| `choose_taste` | there is nothing to start recommendations from: lets the user say what they like. It is no fault |
| `update_programs` | how to bring the programs up to date that YouTube and Spotify often break |
| `edit_settings` | the settings |
| `create_config` | make the config file, from the example |
| `restore_config` | the config file cannot be read: go back to the last one that could; the broken file is kept beside it |
| `set_aside` | a file with your choices is damaged: go on without it; it is kept, and `-n` says what is lost |
| `set_secret` | the keys and passwords of services: which are missing, and set one |
| `edit_rules` | a rule names a playlist that is gone: the rules, to change it there |
| `smart_starters` | smart playlists to begin with |
| `count_plays` | count what is played, all the time |
| `earlier_days` | let the daily playlists that are there now go with their songs, like new ones |
| `import_history` | read the file with earlier years from Spotify |
| `next_song` | go on to the next song |
| `find_duplicates` | songs that may be there twice: compare the files, and merge them |
| `show_activity` | what runs now, and what Tarab did before |
| `refresh_players` | tell the players about the playlists again |

Each of the `findings` of `doctor` has such an `action`, a `song` (see `missing-songs`) or `advice`: the next step as a
sentence, and for one that is `fixable` what the repair does. `setting` is the key of the setting that it is about, or `""`.

A name that a program does not know, from a newer Tarab, is to be treated like `""`.

### The settings, for programs

`tarab config options` lists every setting with its label, what it is now, and what it can be. With `--json`,
`data` is:

```json
{"settings": [
   {"key": "download.format", "type": "choice", "group": "Downloads", "advanced": false,
    "label": "Audio format", "help": "", "danger": "", "action": "", "example": "", "path": "",
    "default": "mp3", "value": "opus", "origin": "config", "min": null, "max": null, "others": false, "needs": null,
    "words": "download format audio downloads new songs mp3 opus flac",
    "choices": [{"value": "mp3", "label": "MP3", "usable": true, "here": true, "why": "", "danger": ""}]}],
 "parts": [{"name": "folders", "label": "Folders of your library", "command": "tarab library", "words": "..."}],
 "groups": [{"name": "Downloads", "sections": [{"title": "New songs", "items": ["download.format", "..."]}]}],
 "secrets": [{"key": "lastfm.api_key", "label": "Last.fm API key", "set": true, "origin": "environment", "...": ""}],
 "lists": {
   "push_privacy": [{"value": "PRIVATE", "label": "Private: only you", "usable": true, "here": true, "why": "", "danger": ""}],
   "playlist_files": [{"value": "m3u8", "label": "M3U8 (most players)", "extensions": ["m3u8", "m3u"],
                       "usable": true, "here": true, "why": "", "danger": ""}]}}
```

- `groups` says what is where, in the order to show it: `[{"name", "sections": [{"title", "items"}]}]`. An item is the `key`
  of a setting or the `name` of one of `parts`. Those are things among the settings that are no keys of the config file:
  `{"name", "label", "command", "words"}`, where `command` does the same in a terminal, or is `""`. Leave out a part whose
  name you do not know.
- `words` are all that a setting or part is found by: a search has found it when each typed word begins one of them,
  without `-` in both. When that finds nothing, one letter that is wrong, missing or too many is forgiven where the word
  that is meant has five letters or more. `config options WORD…` gives only what these find.
- `settings` are in the same order; those of one `group` follow each other. `advanced` ones are rarely needed, and the last
  of their section. `help` can be empty. `danger` is a text to confirm before a switch is turned on (empty: no need to ask).
- `action` is what these texts lead to, to be offered beside them, or `""`: see
  [above](#what-a-message-leads-to-for-programs).
- A choice has a `danger` too: a text to confirm before that value is chosen (empty: no need to ask).
- `path` is `file` or `folder` when a text names one on this computer, so that a dialog can choose it.
- `type` is `switch` (true or false), `choice` (one `value` of `choices`), `number` (whole, from `min` to `max`;
  `null` is no limit), `text`, or `lines` (a list of texts). `lines` have `choices` too when the texts are known names.
  `others` is true when a value that is not in `choices` is accepted as well.
- `value` is what holds now, `origin` where it comes from: `config` or `default`. `default` is `null` when not setting
  it means something of its own, which `help` then says. Give `value` to `config set KEY VALUE`; `config unset KEY`
  goes back to the default. A choice with the value `""` stands for "not set": use `unset` for it.
- `needs` is `null`, or `{"key", "values"}`: this setting does something only while that other one has one of these
  values, so show it only then.
- A choice with `usable` false cannot work on this computer now, and `why` says why (a program is missing, no user
  name is set). With `here` false it never can on this system, so do not offer it. A value that is set stays in the
  list in any case.
- `secrets` never have a value: see [below](#the-secrets-for-programs). `config set` refuses them.
- `lists` are choices of commands and no settings: `push_privacy` for `push ytmusic --privacy`, the default first,
  `remotes` for `pull` and `diff --remote`, and `playlist_files` for `export --format`; `import` reads all of their `extensions`.

Names, defaults, limits and choices are those that Tarab works with, those of plugins included. Smart playlists
(`smart.*`) are not in the list: `tarab smart` shows them.

### The secrets, for programs

`secrets` of `config options --json`, and `secrets` in the `data` of `config secret --json`, have a row for each key or
password that Tarab can use:

```json
{"key": "lastfm.api_key", "label": "Last.fm API key", "help": "You get it together with the API secret.",
 "page": "https://www.last.fm/api/account/create", "action": "login_lastfm",
 "set": true, "origin": "environment", "in_file": true, "variable": "TARAB_LASTFM_API_KEY",
 "note": "TARAB_LASTFM_API_KEY is set in the environment, and counts before the one that is saved here."}
```

- No row has the value, a part of it, or its length. There is no way to read one back.
- `page` is where to get it, or `""`. `action` is what comes next once it is set, or `""`.
- `origin` is what counts now: `environment` (the variable `variable`), `file` (`secrets.toml`), `config` (only
  `spotify.client_secret` can be in `config.toml`), or `""` when there is none. `set` is whether there is one at all.
  It is `null` when `secrets.toml` is damaged or cannot be read: `note` says so then.
- `in_file` is whether `secrets.toml` has one: only then is there something to clear.
- `note` is a sentence to show when what is saved here is not what counts, or `""`.

To change one, `tarab serve` has a method of its own. `command` and `start` refuse `config secret`.

```json
{"jsonrpc": "2.0", "id": 1, "method": "secret", "params": {"key": "lastfm.api_key", "value": "..."}}
{"jsonrpc": "2.0", "id": 2, "method": "secret", "params": {"key": "lastfm.api_key", "clear": true}}
```

- The `result` is the row as it is afterwards. Show its `note`: the change may have no effect.
- What is wrong comes as `error` with a `message` for the user, which has neither the value nor the key that was sent: an
  unknown key, an empty value, one with a line break in it, a file that cannot be written.
- Send what was typed, unchanged: one line end after it, as from pasting, is taken off. Spaces at the ends stay, as they
  can belong to a password. A value of spaces only is refused like an empty one.
- When the environment has one, the value is saved all the same: `in_file` is true, `origin` stays `environment`, and
  `note` says that the saved one is not what counts.
- It is no job. It comes in no event, in no log and not in `activity`. Ask `config options` again afterwards.

### Updates, for programs

`tarab --json update check`, and what `update get`, `skip` and `seen` return:

```json
{"installed": "0.4.0", "newest": "0.5.0", "is_newer": true, "only_gui": false, "skipped": false, "notes": "...",
 "installed_notes": "...",
 "url": "https://github.com/ChematWalid/musicctl/releases/tag/v0.5.0", "published": "2027-01-10T08:00:00Z",
 "size": 17785009, "ready": false, "kind": "uv", "possible": true, "why_not": "",
 "checked": "2027-01-10T09:00:00+00:00", "looked": true, "mode": "ask", "failed": ""}
```

- `installed` is the version of the command or of the GUI, whichever is older, and `is_newer` compares with that.
  `only_gui`: the command needs no update, and the GUI does.
- `notes` is plain text of at most 20 KB. `size` is in bytes, of all files that this computer needs.
- `installed_notes`: the same for the `installed` version, also without a network and when a newer one is known; `""`
  when it is not known.
- `ready`: `update get` was here, and `update install` needs no download any more.
- `kind` is `windows`, `uv`, `checkout` or `other`. When it is not `possible`, `why_not` says what to do.
- `checked` is the last look (`""`: never; then `newest` is the installed version). `looked`: GitHub was asked just now.
- `failed`: why the last update did not work, until `update seen`.
- Without a network `update check` is an error, whose envelope has what is remembered as `data`; with `--if-due` it is
  no error, and `looked` is `false`.
- `update get` reports its progress in percent, and can be cancelled. `tarab serve` refuses `update` and `update install`,
  which would replace the server itself: a client starts `tarab update install --after PID` and ends.
- `update install` returns `{"version": "0.5.0", "done": true}`. On Windows `done` is `false`: the installer goes on by
  itself, and `update check` knows afterwards how it went.

### The server for the phone, for programs

`tarab --json phone status`, and what `phone on` and `phone off` return:

```json
{"on": true, "running": true, "possible": true, "why": "", "ok": true, "reach": "tailscale",
 "addresses": ["http://127.0.0.1:8766"], "user": "tarab", "has_password": true,
 "last_seen": {"at": "2026-12-24T18:30:00+00:00", "app": "Tempus"},
 "apps": [{"name": "Tempus", "system": "Android", "page": "https://github.com/eddyizm/tempus",
           "tried": "phone", "hint": ""}]}
```

- `on`: the system runs it by itself. `running`: it answers now, whoever started it. `ok` is `null` while it is off.
- `possible` is `false` where the system cannot run it, and `why` says the reason. `phone on` then ends with an error.
- `addresses`: with `home`, what to type into the app, or none without a network. With `tailscale` it is only for this
  computer; the address for the app comes from Tailscale.
- `last_seen` is the last login that worked, or `null`.
- `tried` is how Tarab was tried with this app: `phone`, `emulator`, or `requests`, which means only what the app
  asks for, taken from its source.
- The password is never in it. `tarab serve` has a method that makes a new one and gives it to the client that asks:

```json
{"jsonrpc": "2.0", "id": 1, "method": "phone_password"}
{"jsonrpc": "2.0", "id": 1, "result": {"user": "tarab", "password": "..."}}
```

It comes in no event, in no log and not in `activity`. `command` and `start` refuse `phone password`.

## 12. Your own plugins

Put Python files in `~/.config/tarab/plugins/`. Each `*.py` file runs once at startup and
registers what it adds. This complete example adds a filter field, a pipeline stage and a lyric
source; save it as `~/.config/tarab/plugins/mine.py`:

```python
"""Filter field `live`, pipeline stage `one-per-artist`, lyric source `folder`."""

from pathlib import Path

from tarab.lyrics import lrc
from tarab.lyrics.sources import LYRIC_SOURCES, FetchedLyrics
from tarab.query.expr import FIELDS, Field
from tarab.query.stages import stage

FIELDS.register(
    "live", Field("flag", lambda track, ctx: "live" in track.title.lower(), "yes/no: a live version")
)


@stage("one-per-artist", "filter", "The first track of every artist")
def one_per_artist(args, tracks, run):
    first = {}
    for track in tracks:
        first.setdefault(track.artist, track)
    return list(first.values())


class FolderLyrics:
    """Reads ~/Lyrics/Artist - Title.lrc."""

    name = "folder"
    provides_words = False

    def fetch(self, query):
        file = Path.home() / "Lyrics" / f"{query.artist} - {query.title}.lrc"
        return FetchedLyrics(lines=lrc.parse(file.read_text(encoding="utf-8")) if file.is_file() else [])


LYRIC_SOURCES.register("folder", FolderLyrics())
```

Then:

```sh
tarab plugins                                        # what each file added, or why it was not loaded
tarab list --where 'live:yes'
tarab "library | one-per-artist | add Sampler"
```

Lyric sources are used when the config names them: `[lyrics] line_sources = ["folder", "lrclib", "netease"]`
(`word_sources` for word timing).

| To add | Register in | Used by |
| --- | --- | --- |
| command | `tarab.commands.COMMANDS` | `tarab NAME`, statements |
| player or app | `tarab.sinks.SINKS` | every playlist write, `[sinks.NAME]` |
| playlist file format | `tarab.formats.FORMATS` | `import`, `export` |
| download site | `tarab.download.providers.URL_PROVIDERS` | `add URL` |
| play history | `tarab.history.HISTORY` | `--source NAME`, `[history] source` |
| health check | `tarab.health.CHECKS` | `doctor` |
| remote playlists | `tarab.sources.SOURCES` | `sync NAME` |
| filter field (lower-case name) | `tarab.query.expr.FIELDS` | `--where`, `--NAME` on sources, smart playlists |
| pipeline stage | `tarab.query.stages.STAGES` (or `@stage`) | pipelines; `clauses=`, `takes_clauses=` and `takes_filter=` extend the grammar |
| lyric source | `tarab.lyrics.sources.LYRIC_SOURCES` | `[lyrics] line_sources`, `word_sources` |
| section of the start page | `tarab.services.home.SECTIONS` | `home`, Home in the window: the first seven with something to show |
| starter for smart playlists | `tarab.smart.starters.STARTERS` | `smart starters` |
| genre provider | `tarab.tagging.GENRE_PROVIDERS` | `tag genres`, after MusicBrainz and Last.fm |

Register an instance, not a class. The methods each type needs are described in the `base.py` next to its
registry. Raise `tarab.errors.TarabError` for expected failures such as a service being down.

- **A plugin is a program that runs with your rights.** Only install files you have read.
- The directory and its files must belong to you (or root) and must not be writable by anyone else;
  otherwise they are refused with a warning (`chmod go-w FILE`).
- Plugins are never read from the current directory or from next to a `-c` config.
- A broken plugin is skipped with a warning; everything else keeps working.
- Files starting with `_` or `.` are ignored. A plugin is one file; it cannot import a file next to it.
- `[plugins] enabled = false` in the config switches the directory off. Plugins installed as Python
  packages (entry points) are not affected.
- The package was called `tarab` before. A plugin that imports `tarab.…`, or a package with entry points such as
  `tarab.sinks`, goes on working: both names are the same modules.

---

## 13. Where things live

| What | Where |
| --- | --- |
| Audio (one copy each) | `[paths] tracks_dir` |
| Playlists (`.m3u8` + link folders) | `[paths] playlists_dir` |
| Config | `~/.config/tarab/config.toml` (fallback `~/.config/spotify-sync/config.toml`) |
| Plugins | `~/.config/tarab/plugins/*.py` |
| Themes of the GUI | `~/.config/tarab/themes/*.toml` |
| Secrets | `~/.config/tarab/secrets.toml`, `ytmusic_auth.json` |
| State, caches, snapshots, sync.log | `~/.local/state/tarab/` |
| Files of the newest version of Tarab | `~/.local/state/tarab/update/` |
| Completion / navi / tldr | `~/.zsh/completions/_tarab`, `~/.local/share/navi/cheats/tarab.cheat`, `~/.local/share/tealdeer/pages/tarab.page.md` |
