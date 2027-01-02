# tarab-gui

A native desktop window for Tarab, for Linux and Windows. `tarab` does all the work: the GUI asks its
server (`tarab serve`) and shows the answers.

## Install a release

On Windows the installer has the window and `tarab`: [docs/WINDOWS.md](../docs/WINDOWS.md).

On Linux, download `tarab-gui-*-linux.tar.gz` from the [releases](https://github.com/ChematWalid/musicctl/releases)
(x86-64, glibc 2.28 or later), unpack it and run `./install.sh` inside. It needs no Rust. Install
`tarab` itself too (see the main README).

To update, `tarab update` does all of it. By hand, do the same with the new release: `./install.sh` says which version it replaces, and
`uv tool install --force ./musicctl-*.whl` replaces `tarab`, which has to be of the same version. A GUI that is open is not disturbed; close
it and open it again. `./install.sh --older` goes back to an older version. `tarab-gui --version` says which one you
have. On Windows the new installer does all of it.

## Build and run

You need Rust 1.89 or later (`rustup`), and a working `tarab` (see the main README).

```sh
cd gui
cargo build --release --locked
./target/release/tarab-gui                   # uses `tarab` from PATH and its config
./target/release/tarab-gui -c other.toml     # another Tarab config
TARAB=/path/to/tarab ./target/release/tarab-gui
```

`./install.sh` installs it and adds it to your application menu (rofi, GNOME, KDE...), with its icon in every usual size.
In a source checkout it builds it first.
It installs into `~/.local` only.

It runs on X11 and Wayland, and needs no GPU. On X11 it needs the library libxkbcommon-x11, which most desktops have
already, and ends at once without it: `libxkbcommon-x11-0` on Debian and Ubuntu, `libxkbcommon-x11` on Arch and Fedora. Arabic needs a font that has it, such as Noto Sans Arabic.

## Use

The covers come from your files (`tarab cover`); a song without one gets a plain sleeve of its
own. The window takes its accent from the cover that plays, adjusted until text is readable.

- **Logo**: at the top of the sidebar, with the name where it is wide and as the letter ط in the rail, in the colours
  for a light or a dark theme.
- **Sidebar**: Ctrl+B or the button at its top makes it a rail of icons and covers, with the names as tooltips, and
  wide again. Drag its right edge to make it wider or narrower (far to the left it becomes the rail; a double click
  gives it its usual width). In a window narrower than 1000 px it is a rail, and opens over the page. It has the pages, and below them up to ten playlists: those you pinned (right-click, “Pin to the top”, or
  `tarab playlist pin Gym`), then those played last, then by name. “All playlists” at their end opens the
  page with the rest, where the liked songs always come first. What is not needed every day is in **Tools**, which opens and closes with a click or the arrow keys, and
  shows the number of running jobs and a red dot when something failed since you last looked under Activity → Failed.
- **Home**: the page that the window opens on. It shows the list to go on with, at the song and second where it
  stopped; the playlists made for you; songs you do not have; what you play often, what you have not heard for half a
  year and what is new; and your playlists. A row with nothing in it is not shown. The play button on a cover plays
  the song and then the rest of its row. Tab goes from row to row, the arrows from card to card. **Recommended
  songs** ask first: to find them, the names of songs that you play, and the genres and artists that you like, go to YouTube Music, about once a day; you can
  change that in Settings → Recommendations. Without a network the last ones stay, with their date. In a terminal:
  `tarab home`, and `tarab query 'home on_repeat | play'`.
- **Player bar** (always there): the song (a click opens **Now playing**, and another one leads back) and the list it comes from (a click on “from …” opens it), shuffle, previous, play or pause,
  next, repeat, position, **Up next**, mute and volume. A click on shuffle or repeat goes to its next mode, a
  right click shows all of them; a dot below the icon says that it is on, and a “1” that this song repeats.
  Both stay on for the next list. Smart shuffle prefers songs you have not heard lately and needs mpv.
  Used again, **Up next** leads back to where you were. The mouse wheel over the volume changes it by 5. A right click on the bar has **Stop**. When nothing plays it shows the last song: Play goes on where it stopped.
  The media keys of the keyboard work too, also while the music plays on without the window ([which player gets them](../README.md#media-keys)).
- **What plays** has a glow and moving bars on its cover in the sidebar and among the playlists, and “Pause” instead
  of “Play” at the top of its list, also when `tarab play` started it in a terminal. Previews and music of other
  programs mark nothing.
- **Library and playlists**: click selects, Ctrl+click, Shift+click, Shift+arrow and Ctrl+A select more,
  double-click, Enter, or the play button on the cover plays from there on through the list, right-click
  shows everything that can be done (“Play only this” stops after the song; “Play next” and “Add to the queue”
  leave the music on). Several selected songs get
  a bar below the list, and play alone. Songs in **Up next** and playlists on their page are selected in the same way, and the check mark on the cover of a playlist selects it too. Several playlists play, go to the queue or into another playlist, are pinned, pushed, exported or deleted together, and one Undo brings back all that were deleted. “Play” and “Shuffle” at the top always mean the whole list; “Shuffle” also turns the mode on. Drag a row, or all
  that are selected, to move it in the playlist's own order: it goes to where the line is. “More” has undo, earlier versions (a list with what
  changed, and “Go back to this”), rename, a lasting shuffle, remove duplicates, add other playlists, a new
  playlist from a part, “Push or export” and delete. “+” beside Playlists creates, imports and exports all.
  A pin before the number marks a song that you added by hand, so a sync keeps it.
- **Playlists**: all of them on one page, as cards to recognise them by or as a table to compare them, sorted
  by name, songs, playing time, plays, last played, last changed, created or artists. Type a part of a name, or
  choose a kind: yours, filled by a rule, recommended for a day, or copied from a service. Those for each day
  come first, today's larger; while there is none, it can be made there. “New smart playlist” and “Smart playlists” lead to the
  playlists that fill themselves. Double-click or Enter opens one, its play button or its menu plays it, a right
  click or “…” has its menu, the arrows go from card to card. In a terminal:
  `tarab list --playlists --sort last_played --kind smart`.
- **The cover of a playlist**: “Cover” in its menu takes a picture of yours (JPEG, PNG or WebP), which stands for it on every
  page, or gives it up again for the covers of its songs; that asks first, as it cannot be undone. Nothing changes at the
  service that a playlist comes from. In a terminal: `tarab playlist cover NAME --image FILE`.
- **Artists and albums**: a click on the name of an artist or album, wherever it is, opens its page: an artist
  has the albums and the most played songs above all songs (a low window has the albums in a menu).
  The menu of a song has “Go to artist” and “Go to album”. The play button on a cover plays it. The library
  shows its songs, artists or albums. In a terminal: `tarab artist NAME`, `album NAME`, `artists`, `albums`.
- **Back** (at the top left of every page, Alt+←, or the button of the mouse) leads to the place before, with its
  filter, selection, position and open tab. Without a place before, it leads to the page that this one belongs to, such
  as from a playlist to all playlists.
- **Covers and names** always do something if there is something to play or a page: the cover of a song plays it, that
  of a playlist or album opens it, and the name of an artist, album or playlist is a link. On **Now playing** the cover
  and the title open the album (without one, the list that plays), and a click on **Next** plays that song now. What
  the library does not have is plain text.
- **Menus**: a right click on a song, playlist, artist, album, queued song, suggestion, lyric line or activity opens its
  menu; it is the same one wherever the thing is shown. Shift+F10 opens it for the row that has the keyboard, and the
  arrows, Enter and Escape work in it. A right click on a row that is not selected selects it. Whatever is in a menu
  is also a button or a command. The menu of a smart playlist has “Update now”, “Edit rule…” and “Delete rule…”, that of a
  run under Activity “Show details”, and that of the heading of the playlists “Sort by”. “Show in folder” is `tarab reveal FILE`.
- **Dragging**: drag a song from any list, search result, card or statistic, a playlist on the page of all playlists, or all that are selected, onto a playlist in the sidebar, onto the “+” above them for a new
  playlist, or onto “Up next” in the player bar. Hold them over the narrow sidebar to open it, or over “Playlists” to
  open that page and drop them there. The song stays where it is, or leaves its playlist if you hold Shift when you let it go. With Ctrl you are asked for the
  place in the playlist. One that is there already is not added twice, Undo takes it back and Escape cancels. Drop files from the file manager on the window to import playlists or to copy
  songs into the library (`tarab import FILE`); it asks first. “Add to” in the menu does the same without dragging.
- **Likes**: the heart of a song (player bar, Now playing, lists, details, menu) puts it into the playlist of liked
  songs or takes it out; `L` does that for the song that plays. On a preview it downloads the song too. In a
  terminal: `tarab like`, `unlike`, `liked`; which playlist it is: `[library] liked`.
- **Sorting**: click the name of a column (again: the other way round; a third time: the list's own
  order) or use “Sort”, which has all orders. It is only a view, kept for each list, and the songs play
  in it; “Save this order” in “More” makes it that of the playlist. Smart and daily playlists have neither this nor “Shuffle the order”: Tarab gives them theirs. Songs move only in “Own order”.
  In a terminal: `tarab list Liked --sort artist`, `tarab playlist sort Liked artist`.
- **Details** (tags and lyrics) of the selected song open and close with their button or `I`. **Edit tags…** there and in the menu
  of a song changes title, artist, album, year and genre in its file (`tarab tag edit FILE`); Undo takes it back.
- **Search** (Ctrl+F or `/`) finds songs, artists, albums and playlists by name, and lyrics, while you type: a few of
  each, the best first, and “Show all”. Typing mistakes are forgiven (`ketle` finds *kettle*), as are accents and
  the ways to write Arabic letters. Names lead to their pages, and Back to the results.
  Enter plays the best result, Down goes into the list, Escape clears the words and
  then leaves. From an open playlist it looks there first; “Everywhere” is beside the field. When nothing is found,
  the page has what to do next, such as looking for the song on YouTube Music. In a terminal:
  `tarab search --group ketle`, `tarab search --in Gym ketle`.
- **Filter** narrows the list or the results by genre, year, plays, when a song was added, and whether it is in no
  playlist, or by your own words (`genre:rap plays>3`, then Enter). A line above the songs says how many it hides;
  “Clear” ends it, and so does opening another list. In a terminal: `tarab list --where 'genre:rap plays>3'`.
- **Now playing**: the cover, the next song, and beside them the lyrics or **Up next**: the list of the
  player (mpv), also when it was started in a terminal. Double-click or Enter plays a song of it now; drag it
  to where the line is, or Alt+U and Alt+D, to move it; Delete or the cross takes it out. Both work for several too. The lyrics follow the song, word by word when their times are known.
  Scroll to read elsewhere: they come back after 5 s, or at once with **Follow the song**.
- **Fetch lyrics**: in the menu of one or several songs, and as a button on Now playing and in the details of a song
  that has none, or none with times. What is found shows at once, also for the song that plays. If nobody has them,
  **Write them down by listening** does that, once whisper is set up. In a terminal: `tarab lyrics fix SONG...`.
- **Edit lyrics…**: in the menu of one song, in its details and on Now playing, which also say who the lyrics are from.
  They are one text, with a time such as `[00:21.00]` in front of each line, or without any. To set times by ear, play
  the song in the dialog and press “Set the time of this line” (Ctrl+T) as each line begins. When the times of
  the words are known, **Times of the words** shows them, and the button sets that of the word with the cursor; a
  correction keeps them either way. Ctrl+Enter saves. “Remove
  lyrics” and “Write down again…”, for those that whisper wrote, are there too, and Undo takes each of them back. What
  you typed stays when you close the dialog, until the GUI closes, which asks.
- **Discover**: songs you do not have, from what you play and like, playlists, an artist, a genre or a tag; the last
  ones are there at once. The first button of a song streams it (**Preview**) without saving it: your music waits,
  paused, and is in the player bar again when you stop the preview. Next and previous go through the suggestions.
  Then add it to a playlist, which downloads it, look for more like it, or say that you are not interested (Undo
  takes that back). **Each day** has a new playlist every day, once you turn it on: a timer downloads it, or this
  window when it is open and the timer did not. Older ones carry their date.
  **Save** on the card or the page of a day makes it a playlist like any other, under a name of your choice. If songs
  of a day are to go with it (Settings), the card says when. What went is on the page Activity, with **Bring back**.
  **Add a song** by name or link; some words, such as `juno harbour`, show what YouTube has for them in a few seconds.
  When no result of the search is surely the song, nothing is downloaded: the closest ones are listed there, each with
  its cover and what is different, to listen to, to add to the same playlist or to open in the browser. So are the
  songs that an import did not find. The page Activity has the same list at the run that asked for them.
- **Query**: any `tarab query` program. Examples that only show something run with a click. The screen lists the steps and fields, and marks where a
  query is wrong. **Play** and **Save as playlist** take the result, or the songs selected in it; a
  query that changed something is not run again for that.
- **Smart playlists** (the button on the page Playlists): make one from a ready rule or from scratch, with the songs it finds shown
  while you write it. Each rule is described in words. A new one cannot take the name of a playlist. Deleting one asks whether its playlist goes too.
- **Setup**: the first start asks where the music goes, which songs there are already, what programs are missing, and
  which genres and artists you like (recommendations start from them, so that there is music without a single play), and
  what may be counted or sent. Closed in the middle, it goes on there the next time. Each question can be skipped, and every answer is kept at once. The programs are looked for again when you come back from the
  terminal; music that could not play without one has a button there. “Run the setup again” is
  in Settings, Library. Everything else has its own place and never opens the guide: **Show the programs** (there, and
  beside a job that lacks one) opens the page **Programs**, and songs and what you like are added in Settings. When the folder of the library is missing (a disk that is not connected), Home says so and
  never begins an empty one in its place.
- **Settings, Library**: where songs and playlists are, how much room they take, and moving them to another folder. A
  move first says what it does; one that broke off can go on. Songs of any folder can be added: copied, moved or left
  where they are.
- **Statistics**: what you play most, and what the library is made of. Every cover plays; artists, albums, genres and
  decades open their songs.
- **Your year** (a button in Statistics, and a card on Home in December and January): the year in chapters, as
  `tarab wrapped` tells it. One fills the page, in the colours of its cover. ← and →, the dots and the buttons go
  through them, and so does Space while nothing is in the player; no chapter moves on by itself. Another year can be
  chosen. The top songs can be played (the most played of all time first) or saved as the playlist “Top Songs 2026”,
  and a chapter as a PNG picture. The last page adds plays of earlier years from the file that Spotify sends.
- **Sync and services** (sync, push, pull, compare, other players, scrobbling) and
  **Maintenance** (tags, duplicates, problems, lyrics, backup, plugins). Songs that a sync could not download are under
  Problems until they are there, with the closest result to add. What can be repaired comes first there, with one button
  that says what it will do before it does it; “Needs you” has the rest, each with the button for its next step. “Preview” beside a button that changes much
  lists what it would download, add, remove or delete, and changes nothing. A playlist that is new on YouTube Music
  is private, unless you choose otherwise. “Preview” in the question before a push also lists which videos are
  corrected. “Details” after it, or **Show the last push** here, has for each playlist how many songs were pushed and
  corrected, which were left out and why, and whether YouTube shows them yet. In a terminal: `tarab -n sync`, `tarab push ytmusic Liked --privacy UNLISTED`.
- **Settings, Appearance**: the themes as cards, each with a small picture of itself. Filter them (light, dark, pink, colourful,
  yours) or type a word; a click turns one on, and the menu on a card has its sides, a copy, a file to export, and for
  your own also change, rename and delete. The arrows go from card to card. Every change can be undone. What a theme makes
  hard to see is drawn a little lighter or darker, which the GUI says once; **Keep my colours** leaves them. In the
  editor the GUI itself shows each change at once, on every page. Close it and the theme from before is back, and what
  you changed waits as a draft. Ctrl+Z there undoes the last field. Drop a theme file on the GUI to import it. Ctrl+Shift+T brings the usual look back.
  Above the themes are the **fonts**, folded: the line says which are chosen, and a click opens the choice of one for all
  texts and one for titles, whatever theme is on. It is open when a search leads there or a font has a problem. Type to find one of those that
  are installed; a line below shows how it looks. The GUI has it from its next start on: **Restart now** does that, and the music goes on.
- **Settings**: groups at the left, or a choice of them where a small window has no room, and a field that finds a
  setting by words, also by those that people use for it. A result opens the group at the setting. The groups come from
  `tarab config options`; the guide [lists them](../docs/GUIDE.md#the-settings). There are: what happens to the music when the GUI closes, new recommendations each day (on or off, how many songs, at what time,
  on which days, from what, and whether their songs go again), “Count what I listen to”
  (a service of systemd that notes what players play, also while the GUI is closed; in a terminal:
  `tarab timer enable watch`; where no systemd runs it is not offered, and the playlist of each day is made while
  the GUI is open), every other setting of Tarab, and the accounts: whether each login still works, whose it is, log in and log out, and the keys
  and passwords of services: whether each is set, set another one, or remove it. A value is never shown again.
  The group **Phone** turns on that a music app on the phone plays from this computer (`tarab phone on|off|status`), says
  what to type into the app, makes a password (shown once), and says which app was here last.
  The group **Updates** says which version this is and whether there is a newer one (`tarab update`). A newer one is
  told by a message, once a day. “See” asks, with **Update now**, **Later** and
  **Skip this version**; “What is new” there unfolds the notes.
  “Update now” downloads it, closes the GUI, and opens it again as the new version; music that plays goes on. While a
  sync, a download or a change runs it says which, and waits for it if you want. What is typed and not saved is named
  before. With “Update by itself” it is put in place when you close the GUI and no music plays. If an update fails, the old version opens
  and says why. After an update the GUI shows once what is new in it; “What is new in this version” in this group shows it again.
- **Activity** (songs that a run could not download are one line that opens the list with their results; only what
  failed is red):
  what Tarab did and does now, from the GUI, terminals and timers, with the cover
  of the playlist or song it was about. “Try again” does the same once more, also for a list of songs. Work of this
  window also has its progress, results and log; the sidebar shows what runs, and cancels it.

A change of a playlist that takes longer than a second is in the sidebar as “Working on it…”, with **Cancel**. It is made
completely or not at all, and a message says which: once it has begun, it is too late to cancel. So it is for a login
and a timer from the start: they do not wait for the library.

What went wrong is said on the page where it happened, until you close the message or leave the page. A message is below
the page, which gets lower for it, so it covers nothing.

Keys (`?` or F1 lists them in the window; single letters do nothing while you type):

| Key | What it does |
|---|---|
| Space, Ctrl+P | Play or pause. On the pages with forms Space is for the box or button that has the keyboard |
| Ctrl+. | Stop |
| Ctrl+→, Ctrl+← | Next, previous song |
| Shift+→, Shift+← | 10 seconds forward, back |
| Ctrl+↑, Ctrl+↓ | Louder, quieter |
| M, S, R, L | Mute, next shuffle mode, next repeat mode, like |
| Enter | Play or open what is selected |
| Ctrl+Space, Ctrl+A | Select a row or a card, or not; select all |
| Shift+arrow | Select the next too, in a list or among the cards of playlists |
| Escape | Clear the selection, then the filter, then the search |
| Delete, F2 | Remove songs from the list, or delete the playlists that are selected; rename the open playlist |
| Alt+U, Alt+D | Move the selected songs up, down |
| Shift+F10 | The menu of what has the keyboard |
| I, Ctrl+Z | Details of the song, undo the last change |
| Ctrl+F, `/` | Search |
| Ctrl+Shift+T | The usual look, if you cannot read a theme or a font |
| Ctrl+1 to Ctrl+5, Q, Ctrl+, | Home, Library, Playlists, Discover, Now playing; Up next; Settings |
| Alt+←, Ctrl+B | Back, narrow or wide sidebar |
| Ctrl+Enter | Run a query |

Tab and the arrows reach the rest.

The window follows the light or dark setting of the desktop, and nothing moves in it when animations are off at its start
(`gsettings set org.gnome.desktop.interface enable-animations false`). Before closing ends running work, it asks. While music
plays that it started, it asks whether to stop it or keep it playing; a window opened later takes that
music over. The next start shows the same page, list and sidebar, in the same size
(`~/.local/state/tarab-gui/window.json`; deleting it only resets the window). Nothing plays by itself.
It uses the `tarab serve` that already runs for the same config, if there is
one, and leaves that running.

## Missing

- The Menu key of the keyboard (beside the right Ctrl): CPUI, up to 0.4.3, does not pass it on. Use Shift+F10.
- Players that need a terminal: use mpv, VLC or Audacious, not cliamp.
- `tarab browse` (fzf), shell completion, and the lyrics view of the terminal: use a terminal.
- Cancelling work that another place started: cancel it there.
- Playing a selection of thousands of songs: the command line gets too long and an error says so.
  Playing a whole playlist or the unfiltered library has no limit.
- A mirrored layout for right-to-left languages. The text itself is shaped and ordered correctly.
- Release binaries for anything but x86-64 Linux and Windows.

## Development

```sh
cargo fmt --check && cargo clippy --all-targets --locked -- -D warnings && cargo test --locked
```

The tests need no screen. In the CI the real GUI is also clicked through on Linux and Windows
([click-through](click-through)): from the first start to a playing song, each page, closing and killing it, and on
Windows the buttons for the window and dragging it. The
pictures are kept with each run (`linux-gui-pictures`, `windows-gui-pictures`).

| Where | Holds |
|-------|-------|
| `src/app/` | the window: its layout, dialogs and colour, and what its commands do |
| `src/screens/` | one module per screen: arranges components, turns what they return into actions |
| `src/components/` | reusable pieces: get what they show as arguments, return what the user did |
| `src/state/` | data, and everything that calls Tarab |
| `src/nav.rs` | the pages and how they are grouped in the sidebar (`NAV`), and the commands with their keys: names that all of the above use |
| `src/colour.rs` | perceptual colours: contrast, and the accent of a cover |
| `src/look.rs` | what a theme says, as Tarab gives it |
| `src/fonts.rs` | which fonts are chosen, which the GUI started with, and why one is not on |
| `src/theme.rs` | makes the colours and sizes of CPUI from that, and has names for all distances and widths |
| `src/text.rs` | times, counts and keys as people read them |

A component never calls Tarab and does not know `Shared` or `Client`. It returns an event:

```rust
match bar.show(ui) {
    Some(PlayerEvent::Next) => shared.control(ui, args!["next"]),
    Some(PlayerEvent::Seek(seconds)) => self.player.seek(ui, shared, seconds),
    ..
}
```

In `src/state/`, `model.rs` is all that the window knows: what was read from Tarab, and what a
finished call may change. A call gets the `Model` back, never a screen, so a screen keeps only what is
typed and chosen in it (its tab, a form) and is given the parts of the model that it shows. `events.rs`
is where the events of Tarab go.

On Windows the GUI has no bar of the system (`platform/title_bar.rs` decides it, `Shared::own_bar` tells it). The three
buttons are then at the top right, and pages and the sidebar begin `Shared::top()` lower. A page that draws up to its
edges adds that itself. `app/tests/own_bar.rs` has the bar on Linux too, and fails when something on a page is under the
buttons.

`client.rs` is the `Client` trait, the only way to Tarab, and `server/` the one over `tarab
serve`. `shared.rs` makes calls off the window's thread, `loaded.rs` holds what was read,
`reading.rs` how far Tarab is with the files of the library, `changes.rs` runs changes, `undo.rs` takes the last one back, `changing.rs` the one that runs now and how it is cancelled, `queue.rs` reads and changes what plays next, `jobs.rs` long work, `activity/`
the log of every place (by day, repeated runs as one, what can be done again; a job knows its entry by the id that
`start` returns), `questions.rs` the
dialogs, `message.rs` short messages (`components/messages.rs` draws them), `notice.rs` those of which one shows at a time, `suggestions.rs` songs to try and what is done with each, `daily.rs`
the playlist of each day and its timer, `home.rs` the rows of Home: how one looks depends on its `kind`, not on its
name, so a new row in `tarab/services/home.py` needs no change here. `browse/` is the list on the screen: what is selected, playing
it, editing it, and the order kept for each list. `sorting.rs` has the table of orders; the test there
reads `tests/golden/sorting.json`, which Tarab writes, so both sort alike
(`UPDATE_GOLDEN=1 uv run pytest tests/test_sorting.py`). The columns of a list are a table too:
`components/track_columns.rs`. `overview.rs` is the page of all playlists; `playlist_order.rs` has its orders and
`tests/golden/playlists.json` holds them to those of Tarab. Every number on it is counted by Tarab
(`tarab/core/playlist_info.py`). `updates/` is what
the GUI knows of newer versions; `app/updates.rs` closes the GUI for one, and `components/notes.rs` draws the Markdown of
a release. `window.rs` is what the window remembers: a new choice is one more field
of `WindowState`, which `app/remember.rs` fills in.
`covers/` gives the cover of a song as an `Art`: it asks for those on screen in batches, reads and
scales them in `picture.rs` off the window's thread, and keeps at most 48 MiB of them.
`covers/of_playlists.rs` is the one place that knows what stands for a playlist: each page asks it with the `Playlist`.

`state/year/parts.rs` says which kinds of content (a number, a ranking, a chart…) each chapter of the year has, by its
id: for a new chapter, add a line. One that is not there shows its headline. `screens/stats/year/parts.rs` draws the
kinds, and `picture.rs` beside it draws a chapter without a window, for the PNG file.

`components/play_cover.rs` draws every cover that plays or opens something (`cover_button`). A bare `cover` does
nothing: `tests/test_architecture.py` lists the places that may have one, each with its reason.
`components/menus/` has one menu for each kind of thing, as data: the right click, the keyboard and the “…” all draw it
(`panel.rs`, as CPUI opens such menus only with the mouse). `state/asked.rs` names what they ask for, and
`picked.rs` and `playlist_actions.rs` do it. Every key is a line of the table in `nav/keys.rs`, which the keymap, the
tooltips and the help read. `state/selection.rs` is what is selected in any list: an entry only says its key (`Selectable`).
`state/dragging.rs` is all dragging: a list says what it carries (`Draggable`), a place what it does with that, or why not
(`DropTarget`, which offers a `Deed`), and `carry_out` does it. `components/draggable.rs` notices that a drag begins, and
`components/drop_target.rs` that it ends on an area or between rows (`drop_between`).

`components/card.rs` is what all cards share (keys, buttons on the cover, menu), and `shelf.rs` a row of them that
scrolls sideways.

The guide is the table `STEPS` in `screens/setup.rs`: for another question, add a line. Only the first start and “Run the
setup again” open it. `screens/programs.rs` draws the programs for the guide and for the page of their own. What `tarab setup` and
`tarab library` say is in `state/setup.rs`.

A new page is an entry in `Page` (`nav/page.rs`) and in one of the tables of `nav.rs`, and its place in `app/layout.rs`. It
draws the way back with `components/header.rs`, and gives its main scroll area to `shared.here.scrolled.keep`.
What a control opens and closes again is a `Dismissible` (`state/dismiss.rs`): a panel, a dialog, or
what plays. Its control calls `activate`. `state/trail.rs` is the one history of places; a new tab or filter that Back has to restore goes into `state/tabs.rs`.

Library logic belongs in Tarab, not here. Tests use a fake `Client` and CPUI's test harness.

The font is [Archivo](https://github.com/Omnibus-Type/Archivo) (SIL Open Font License 1.1,
`assets/fonts/OFL.txt`), cut down to Latin letters and renamed. Other scripts use the desktop's fonts.
A font of the user comes before these. CPUI takes fonts only at the start, so `state/fonts/` finds out what is chosen before the
window opens (it asks Tarab only when the settings were changed since the last time) and draws the sample of another font
beside the window. Any font has to fit: give what has words in it a width with `theme::grown`, which knows the text size and how wide the font is,
or let it take the room it needs in a `flow`. `app/tests/fonts.rs` goes through all pages with a wide font.
`TARAB_PICTURES=FOLDER TARAB_FONTS="DejaVu Sans,Noto Serif" cargo test in_these_fonts` makes pictures of them.

The toolkit is [CPUI](https://github.com/DEEIX-AI/cpui) (Apache-2.0), pinned to 0.4.0. It is young,
and its 0.x minor versions may break the API: read its changelog before upgrading.
