# Tarab

> Manage a local music library and keep playlists in sync across players and services.
> More information: <https://github.com/ChematWalid/musicctl>.

- Add a song (search text, YouTube/Spotify URL or local file) to a playlist:

`tarab add "{{artist - title}}" -p {{playlist}}`

- List playlists, or the songs of one playlist:

`tarab list {{playlist}}`

- Find songs, artists, albums and playlists, also with typing mistakes:

`tarab search --group {{words}}`

- Remove song number 3 from a playlist, then undo it:

`tarab rm {{playlist}} {{3}} && tarab undo`

- Rename a playlist, or move its track number 5 to the top:

`tarab playlist {{rename old_name new_name|move playlist 5 --to 1}}`

- Sync Spotify playlists now (what the daily timer runs):

`tarab sync`

- Play a playlist in the background, then control the player:

`tarab play {{playlist}} --background && tarab player {{toggle|next|previous|seek +30|volume 60|stop}}`

- Go on with the last list where it stopped:

`tarab play --resume`

- Push a playlist to YouTube Music (Metrolist shows it):

`tarab push ytmusic {{playlist}}`

- Bring edits made on YouTube Music back into the local playlist:

`tarab pull ytmusic {{playlist}}`

- Listen to a YouTube song without saving it:

`tarab play --url {{url}} --background`

- Make a playlist of new songs every day:

`tarab timer enable daily`

- Show what a sync, pull or push would change:

`tarab --dry-run {{sync}}`

- Show what to put on now (the last list, what you play often, what is new):

`tarab home`

- Save 20 recommendations based on your most played songs:

`tarab recommend --from-history --size {{20}} --save`

- Combine commands: filter, sort and add songs; `;` separates statements:

`tarab "sync ; from library where {{genre:rap plays:0}} order by title limit {{20}} | add {{playlist}}"`

- Import or export a playlist file (m3u, pls, xspf, jspf, csv):

`tarab {{import|export}} {{path/to/file.xspf|playlist}}`

- Rebuild smart playlists, fill missing genres, check library health:

`tarab {{smart refresh|tag genres|doctor --fix}}`

- Put a newer version of Tarab in place, or only look whether there is one:

`tarab update {{now|check}}`
