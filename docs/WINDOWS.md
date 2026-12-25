# musicctl on Windows

For Windows 10 (1809 and later) and 11, 64 bit.

## Install

Download `musicctl-*-windows-setup.exe` from the [releases](https://github.com/ChematWalid/musicctl/releases) and
start it. It installs for you alone and needs no administrator. You get musicctl in the Start menu, and the command
`musicctl` in every terminal that you open afterwards.

**Windows warns about an unknown publisher.** The file is not signed: a certificate costs money every year. Click
“More info”, then “Run anyway”. To make sure that you have the right file, compare what this prints with the line
in `SHA256SUMS` of the same release:

```powershell
Get-FileHash musicctl-*-windows-setup.exe
```

## The programs that musicctl uses

The page “Programs” of the installer offers those that are missing, all of them ticked: mpv, yt-dlp, FFmpeg, and
spotDL for Spotify, YouTube Music and recommendations. winget, the package manager of Microsoft, gets them, and each
has a licence of its own. “Cancel” stops after the present one. When one cannot be installed, the page says why, and
musicctl itself is installed all the same. What you unticked is not ticked again by a later installer. Removing musicctl
leaves the programs.

Without winget they come from their makers: mpv and FFmpeg from their releases on GitHub, into
`%LOCALAPPDATA%\musicctl\programs`, and yt-dlp and spotDL with uv, whose installer is run first. When that does not work,
the page says why.

Later, or in a terminal:

```powershell
musicctl setup --programs                            # which are there
musicctl setup --install mpv yt-dlp spotdl ffmpeg   # installs those that are missing
```

An installation without questions (`/VERYSILENT`) installs none of them, unless you name them:
`/PROGRAMS=mpv,yt-dlp,spotdl,ffmpeg`. The log (`/LOG=FILE`) says what came of it.

By hand, in a new terminal for each command, so that it finds what the one before installed:

```powershell
winget install --id shinchiro.mpv     # plays
winget install --id yt-dlp.yt-dlp     # new songs from YouTube
winget install --id Gyan.FFmpeg       # converts new songs, and reads their length
```

spotDL, for Spotify, YouTube Music and recommendations, comes with [uv](https://docs.astral.sh/uv/):

```powershell
winget install --id astral-sh.uv
uv tool install spotdl
```

Without winget, `musicctl setup --install mpv ffmpeg` gets those two, and this gets uv:

```powershell
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
```

## A new version

musicctl looks once a day while its GUI is open, and offers it: Settings → Updates, or `musicctl update` in a terminal. It
gets the installer, compares it with the checksums of the release, and runs it without questions. The GUI closes for about
a minute and opens again. If something goes wrong, the GUI says why, and the log of the installer is in
`%LOCALAPPDATA%\musicctl\update`. With “Update by itself” this happens once a day while nobody uses musicctl.
If Windows or a virus scanner does not let the installer start, the old version stays, and the GUI says so with the address
where you can get the installer and start it yourself.

Or start the new installer yourself; the old version need not be removed. It says “Update musicctl 0.1.0 to 0.2.0” and asks
nothing else, except for programs that are missing. It closes the GUI, and the end of the installer opens it again where it was. Music that plays goes on, and
counting is on again if it was. Songs, playlists, plays, settings and logins stay as they are. If the installer cannot
finish, the old version is put back.

The installer of the version that you have repairs it: it puts all files of the program back.

An older version may not understand everything that a newer one saved. So its installer asks first, and puts a backup of
your playlists and settings into your documents (`musicctl restore` reads it). Without questions (`/VERYSILENT`) it
refuses. The installer of 0.1.0 does not do this yet: make a backup yourself before you go back to it.

## Remove it

Settings of Windows → Apps → Installed apps → musicctl → Uninstall. This also turns off counting, the daily
recommendations and the music for the phone. It does not touch your music, and leaves these two folders, which you can delete yourself:

| Folder | What is in it |
| --- | --- |
| `%APPDATA%\musicctl` | your settings, logins, and the keys and passwords of services |
| `%LOCALAPPDATA%\musicctl` | what musicctl remembers: plays, the last song, undo |

## What is different from Linux

- The files with logins, keys and passwords have the rights of the folder `%APPDATA%`: usually you, the system and
  the administrators of the computer can read them. On Linux musicctl gives such a file to you alone.
- The GUI has no title bar of Windows: it reaches to the top edge, with minimize, maximize and close at the top right in
  the colours of the theme. Drag it by the empty top of the page or the sidebar; a double click there maximizes it, and
  a right click opens the menu of the window. Alt+Space, Alt+F4 and the Windows key with an arrow work as in other
  programs. While a question is open, the top does not drag; Alt+Space → Move does.
- mpv plays in the background. VLC can play from a terminal, in the foreground.
- While mpv plays for musicctl, another mpv that you started yourself is not seen.
- cliamp, MPD, cmus and termusic are used only if they run there.

## Ten minutes on a real computer

The tests of every change install musicctl on a Windows machine and click through it, but that machine has no
sound, no keyboard and no accounts. Before a release, somebody with a Windows computer should try this:

1. Install it. Does the warning look as described above? Does a virus scanner say anything?
2. Open musicctl in the Start menu and follow the guide with a folder of a few songs. Is the text sharp?
   Drag the GUI by its top to an edge of the screen, and rest the pointer on the maximize button: does it snap, and do
   the layouts of Windows 11 open? Does it have a shadow, and can you resize it at each edge?
3. Play a song before mpv is there, and follow the button. Install mpv with the copied command and come back: is it
   found by itself? Does the song play, with sound?
4. Press Play/Pause and Next on the keyboard, with another window in front. Do they work? Does Windows show the
   song and its cover next to the volume?
5. Close the window. Does the music go on? Open it again: does it show the song that plays?
6. Turn on “Count what I listen to” in the settings, log out of Windows and in again, and play a song to its end. Is it in
   Statistics? Did a black window flash up at any time?
7. Add a song by its name, with yt-dlp and ffmpeg installed.
8. Log in to Spotify or YouTube Music in the settings, and sync one playlist.
9. Right-click a song → Show in folder.
10. Uninstall it. Are the songs still there?
