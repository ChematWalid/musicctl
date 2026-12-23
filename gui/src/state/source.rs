//! What a list of songs is: the library, a playlist, a search...

use serde::{Deserialize, Serialize};

/// Where the listed tracks come from.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Source {
    Library,
    Playlist(String),
    Artist(String),
    /// `artist` is that of the whole album; empty when nobody is named.
    Album {
        artist: String,
        album: String,
    },
    /// Words found in tags or lyrics, anywhere in the library.
    Search(String),
    /// The same in a playlist.
    Within {
        playlist: String,
        words: String,
    },
}

impl Source {
    /// What its page is called.
    pub fn title(&self) -> String {
        match self {
            Source::Library => "Library".to_owned(),
            Source::Playlist(name) | Source::Artist(name) => name.clone(),
            Source::Album { album, .. } => album.clone(),
            Source::Search(words) => format!("Results for “{words}”"),
            Source::Within { playlist, words } => format!("“{words}” in {playlist}"),
        }
    }

    /// The songs with `words`, in the whole library or `within` a playlist.
    pub fn search(words: &str, within: Option<&str>) -> Source {
        let words = words.to_owned();
        match within {
            Some(playlist) => Source::Within { playlist: playlist.to_owned(), words },
            None => Source::Search(words),
        }
    }

    /// The words, if it is a search.
    pub fn words(&self) -> Option<&str> {
        match self {
            Source::Search(words) | Source::Within { words, .. } => Some(words),
            _ => None,
        }
    }

    /// The playlist that it is, or that it searches in.
    pub fn playlist(&self) -> Option<&str> {
        match self {
            Source::Playlist(name) | Source::Within { playlist: name, .. } => Some(name),
            _ => None,
        }
    }
}
