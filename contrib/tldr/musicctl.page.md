# musicctl

> Manage a local music library and keep playlists in sync across players and services.
> More information: <https://github.com/ChematWalid/musicctl>.

- Add a song (search text, YouTube/Spotify URL or local file) to a playlist:

`musicctl add "{{artist - title}}" -p {{playlist}}`

- List playlists, or the songs of one playlist:

`musicctl list {{playlist}}`

- Find songs, artists, albums and playlists, also with typing mistakes:

`musicctl search --group {{words}}`

- Remove song number 3 from a playlist, then undo it:

`musicctl rm {{playlist}} {{3}} && musicctl undo`

- Rename a playlist, or move its track number 5 to the top:

`musicctl playlist {{rename old_name new_name|move playlist 5 --to 1}}`

- Sync Spotify playlists now (what the daily timer runs):

`musicctl sync`

- Play a playlist in the background, then control the player:

`musicctl play {{playlist}} --background && musicctl player {{toggle|next|previous|seek +30|volume 60|stop}}`

- Go on with the last list where it stopped:

`musicctl play --resume`

- Push a playlist to YouTube Music (Metrolist shows it):

`musicctl push ytmusic {{playlist}}`

- Bring edits made on YouTube Music back into the local playlist:

`musicctl pull ytmusic {{playlist}}`

- Listen to a YouTube song without saving it:

`musicctl play --url {{url}} --background`

- Make a playlist of new songs every day:

`musicctl timer enable daily`

- Show what a sync, pull or push would change:

`musicctl --dry-run {{sync}}`

- Show what to put on now (the last list, what you play often, what is new):

`musicctl home`

- Save 20 recommendations based on your most played songs:

`musicctl recommend --from-history --size {{20}} --save`

- Combine commands: filter, sort and add songs; `;` separates statements:

`musicctl "sync ; from library where {{genre:rap plays:0}} order by title limit {{20}} | add {{playlist}}"`

- Import or export a playlist file (m3u, pls, xspf, jspf, csv):

`musicctl {{import|export}} {{path/to/file.xspf|playlist}}`

- Rebuild smart playlists, fill missing genres, check library health:

`musicctl {{smart refresh|tag genres|doctor --fix}}`

- Put a newer version of musicctl in place, or only look whether there is one:

`musicctl update {{now|check}}`
