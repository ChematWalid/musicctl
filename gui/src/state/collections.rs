//! The artists and albums of the library, as `musicctl artists`, `albums`, `artist` and `album` tell them.

use cpui::Ui;
use serde::Deserialize;

use super::client::Client;
use super::library::{Source, Track};
use super::loaded::Loaded;
use super::shared::Shared;
use crate::args;

#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Album {
    pub name: String,
    /// That of the whole album; empty when nobody is named.
    pub artist: String,
    pub year: Option<u32>,
    pub tracks: usize,
    pub plays: usize,
    /// The song whose cover it has.
    pub file: String,
}

impl Album {
    pub fn source(&self) -> Source {
        Source::Album { artist: self.artist.clone(), album: self.name.clone() }
    }
}

#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Artist {
    pub name: String,
    pub albums: usize,
    pub tracks: usize,
    pub plays: usize,
    /// The song whose cover stands for them.
    pub file: String,
}

/// What a page says besides its songs.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct About {
    /// As it is spelled most often.
    pub name: String,
    /// Of an album.
    pub artist: String,
    pub year: Option<u32>,
    pub plays: usize,
    /// Of an artist, the latest first.
    pub albums: Vec<Album>,
    /// The first few songs of an artist.
    pub most_played: Vec<Track>,
    /// Those with one of the songs.
    pub playlists: Vec<String>,
}

impl About {
    /// Whether there is more to show than the songs, as for an artist.
    pub fn has_overview(&self) -> bool {
        !self.albums.is_empty() || !self.most_played.is_empty()
    }
}

#[derive(Deserialize)]
struct Page {
    #[serde(flatten)]
    about: About,
    songs: Vec<Track>,
}

/// The page of an artist or album and its songs, in their order; `None` for other sources.
pub fn page(client: &dyn Client, source: &Source) -> Result<Option<(About, Vec<Track>)>, String> {
    let args = match source {
        Source::Artist(name) => args!["artist", "--", name.as_str()],
        Source::Album { artist, album } => {
            args!["album", format!("--artist={artist}"), "--", album.as_str()]
        }
        _ => return Ok(None),
    };
    let Page { about, songs } = client.command(&args)?.data()?;
    Ok(Some((about, songs)))
}

/// An order of a list, and what musicctl calls it.
pub type Order = (&'static str, &'static str);

pub const ARTIST_ORDERS: &[Order] = &[
    ("--sort=name", "Name"),
    ("--sort=tracks", "Most songs"),
    ("--sort=plays", "Most played"),
    ("--sort=last_played", "Last played"),
    ("--sort=added", "Newest here"),
];
pub const ALBUM_ORDERS: &[Order] = &[
    ("--sort=name", "Name"),
    ("--sort=artist", "Artist"),
    ("--sort=year", "Year"),
    ("--sort=plays", "Most played"),
    ("--sort=last_played", "Last played"),
    ("--sort=added", "Newest here"),
];

/// All artists or albums, in the order that was chosen.
pub struct List<T> {
    pub rows: Loaded<Vec<T>>,
    /// The option of the order.
    pub order: &'static str,
}

impl<T> Default for List<T> {
    fn default() -> Self {
        List { rows: Loaded::default(), order: ARTIST_ORDERS[0].0 }
    }
}

#[derive(Default)]
pub struct Collections {
    pub artists: List<Artist>,
    pub albums: List<Album>,
}

impl Collections {
    /// Has both read again when they are shown.
    pub fn reload(&mut self) {
        self.artists.rows.reload();
        self.albums.rows.reload();
    }

    pub fn read_artists(&mut self, ui: &Ui<'_>, shared: &Shared) {
        let List { rows, order } = &mut self.artists;
        if rows.is_new() && !rows.loading {
            shared.read(ui, rows, |model| &mut model.collections.artists.rows, args!["artists", *order]);
        }
    }

    pub fn read_albums(&mut self, ui: &Ui<'_>, shared: &Shared) {
        let List { rows, order } = &mut self.albums;
        if rows.is_new() && !rows.loading {
            shared.read(ui, rows, |model| &mut model.collections.albums.rows, args!["albums", *order]);
        }
    }
}
