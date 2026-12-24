//! What a search finds, by kind.

use serde::Deserialize;

use crate::state::browse::Browse;
use crate::state::client::Client;
use crate::state::library::{Source, Track, search_args};
use crate::state::problem::Problem;

/// What is searched.
#[derive(Clone, Debug, PartialEq)]
pub struct Question {
    pub words: String,
    /// The playlist to look in.
    pub within: Option<String>,
    pub filter: String,
    pub limit: usize,
}

/// The results for some words.
#[derive(Default)]
pub struct Found {
    pub words: String,
    /// What was searched for instead, as nothing has the typed words.
    pub corrected: Option<String>,
    /// The one with the best result first.
    pub groups: Vec<Group>,
}

pub struct Group {
    pub kind: Kind,
    /// How many there are, also those that are not in `items`.
    pub total: usize,
    pub items: Items,
}

pub enum Items {
    /// Songs can be selected, played and added like those of any list.
    Songs(Box<Browse>),
    Names(Vec<Named>),
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    Songs,
    Artists,
    Albums,
    Playlists,
    /// Songs that have the words only in their lyrics.
    Lyrics,
}

/// An artist, an album or a playlist.
#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Named {
    pub name: String,
    /// Of an album.
    pub artist: String,
    pub year: Option<u32>,
    pub tracks: usize,
    /// The song whose cover stands for it.
    pub file: String,
}

/// Asks musicctl what `question` finds.
pub fn find(client: &dyn Client, question: &Question) -> Result<Found, Problem> {
    #[derive(Deserialize)]
    struct Row {
        kind: Kind,
        total: usize,
        items: serde_json::Value,
    }
    let within = question.within.as_deref();
    let args = search_args(&question.words, within, &question.filter, question.limit, &["--group"]);
    let envelope = client.command(&args)?;
    let words = question.words.clone();
    if envelope.is_empty_result() {
        return Ok(Found { words, ..Found::default() });
    }
    let corrected = envelope.meta.corrected.clone();
    let source = Source::search(corrected.as_deref().unwrap_or(&words), within);
    let group = |row: Row| {
        let items = match row.kind {
            Kind::Songs | Kind::Lyrics => {
                let songs: Vec<Track> = read(row.items)?;
                Items::Songs(Box::new(Browse::of(source.clone(), &question.filter, songs)))
            }
            Kind::Artists | Kind::Albums | Kind::Playlists => Items::Names(read(row.items)?),
        };
        Ok(Group { kind: row.kind, total: row.total, items })
    };
    let groups =
        envelope.data_or_problem::<Vec<Row>>()?.into_iter().map(group).collect::<Result<_, String>>()?;
    Ok(Found { words, corrected, groups })
}

fn read<T: serde::de::DeserializeOwned>(items: serde_json::Value) -> Result<T, String> {
    serde_json::from_value(items).map_err(|error| format!("musicctl answered something unexpected: {error}"))
}

impl Found {
    /// What was found, for the words of a list.
    pub fn searched(&self) -> &str {
        self.corrected.as_deref().unwrap_or(&self.words)
    }

    /// How much there is in all.
    pub fn total(&self) -> usize {
        self.groups.iter().map(|group| group.total).sum()
    }
}

impl Kind {
    /// What is above its results.
    pub fn title(self) -> &'static str {
        match self {
            Kind::Songs => "Songs",
            Kind::Artists => "Artists",
            Kind::Albums => "Albums",
            Kind::Playlists => "Playlists",
            Kind::Lyrics => "In the lyrics",
        }
    }

    /// The list that `named`, which is of this kind, stands for.
    pub fn source(self, named: &Named) -> Option<Source> {
        match self {
            Kind::Playlists => Some(Source::Playlist(named.name.clone())),
            Kind::Artists => Some(Source::Artist(named.name.clone())),
            Kind::Albums => Some(Source::Album { artist: named.artist.clone(), album: named.name.clone() }),
            Kind::Songs | Kind::Lyrics => None,
        }
    }
}
