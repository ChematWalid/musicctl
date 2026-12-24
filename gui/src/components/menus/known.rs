//! Songs, artists and albums that are shown outside of a list of songs, such as in the statistics.

use super::Menu;
use super::song::{SongMenu, collection_menu};
use crate::state::asked::SongAction;
use crate::state::library::{Playlist, Source};
use crate::state::likes::Likes;
use crate::state::lyrics::SongLyrics;
use crate::state::picked::{Named, Picked};

/// What the menus of such things have to know.
#[derive(Clone, Copy)]
pub struct Known<'a> {
    pub playlists: &'a [Playlist],
    pub likes: &'a Likes,
    pub lyrics: &'a SongLyrics,
}

#[derive(Clone, Debug, PartialEq)]
pub enum Thing {
    Song {
        song: Named,
        artist: String,
    },
    /// All of an artist, or of an album by `artist`.
    All {
        source: Source,
        artist: String,
    },
}

impl Thing {
    pub fn artist(name: &str) -> Thing {
        Thing::All { source: Source::Artist(name.to_owned()), artist: String::new() }
    }

    /// The song in `file`, whose `label` is `Artist - Title`.
    pub fn labelled(file: String, label: &str) -> Thing {
        let (artist, title) = label.split_once(" - ").unwrap_or(("", label));
        let song = Named { file, label: label.into(), title: title.into() };
        Thing::Song { song, artist: artist.into() }
    }

    pub fn menu(&self, known: Known<'_>) -> Menu<SongAction> {
        match self {
            Thing::Song { song, artist } => {
                let menu = SongMenu::one(artist, &[], known.likes.has(&song.file), known.playlists);
                SongMenu { lyrics: known.lyrics.wanted(&song.file), ..menu }.menu()
            }
            Thing::All { source, artist } => collection_menu(source, artist, known.playlists),
        }
    }

    pub fn picked(&self) -> Picked {
        match self {
            Thing::Song { song, .. } => Picked::song(song.clone()),
            Thing::All { source, .. } => Picked::all(source.clone()),
        }
    }
}
