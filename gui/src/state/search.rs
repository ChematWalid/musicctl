//! The search while typing: when it asks, and what it found.

use std::time::Duration;

use cpui::Ui;
use serde::Deserialize;

use super::browse::Browse;
use super::client::Client;
use super::library::{SEARCH_LIMIT, Source, Track, search_args};
use super::loaded::Loaded;
use super::shared::Shared;

/// Without a key, before it asks.
const PAUSE: Duration = Duration::from_millis(150);
/// Results of each kind at first.
const FEW: usize = 5;
/// From here on, one letter says enough to search for it: Hebrew, Arabic, Chinese...
const TELLING_FROM: char = '\u{590}';

#[derive(Default)]
pub struct Search {
    pub typed: String,
    /// Looks in the whole library, also from an open playlist.
    pub everywhere: bool,
    /// The kind of which all results are shown, and nothing else.
    pub only: Option<Kind>,
    pub found: Loaded<Found>,
    /// Files that musicctl has read, of all, while it has to do that before it can answer.
    pub reading: Option<(u64, u64)>,
    /// What `found` answers, or will.
    asked: Option<Question>,
    /// What is wanted now, and since when.
    wanted: Option<(Question, Duration)>,
    /// Enter was pressed before the answer came.
    play: bool,
}

/// What was typed, and how its results were shown.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Asking {
    pub typed: String,
    everywhere: bool,
    only: Option<Kind>,
}

#[derive(Clone, Debug, PartialEq)]
struct Question {
    words: String,
    /// The playlist to look in.
    within: Option<String>,
    filter: String,
    limit: usize,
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

impl Search {
    /// Continues with what the window showed last.
    pub fn new(source: &Source) -> Search {
        Search { typed: source.words().unwrap_or_default().to_owned(), ..Search::default() }
    }

    /// Another list is opened: what was typed for the last one is over.
    pub fn follow(&mut self, source: &Source) {
        *self = Search { reading: self.reading, ..Search::new(source) };
    }

    /// What brings its results back; empty while there are none.
    pub fn asking(&self, browse: &Browse) -> Asking {
        match self.is_on(browse) {
            true => Asking { typed: self.typed.clone(), everywhere: self.everywhere, only: self.only },
            false => Asking::default(),
        }
    }

    /// Asks again for what was left.
    pub fn resume(&mut self, source: &Source, asking: Asking) {
        self.follow(source);
        if !asking.typed.is_empty() {
            (self.typed, self.everywhere, self.only) = (asking.typed, asking.everywhere, asking.only);
        }
    }

    /// Whether its results are shown, and not the list of `browse`.
    pub fn is_on(&self, browse: &Browse) -> bool {
        is_enough(self.typed.trim()) && browse.source.words() != Some(self.typed.trim())
    }

    /// The playlist that it looks in, if one is open.
    pub fn within<'a>(&self, source: &'a Source) -> Option<&'a str> {
        source.playlist().filter(|_| !self.everywhere)
    }

    /// Whether what is typed was answered.
    pub fn is_settled(&self) -> bool {
        !self.found.loading && self.wanted.as_ref().map(|(wanted, _)| wanted) == self.asked.as_ref()
    }

    /// Forgets the results, once nobody sees them.
    pub fn rest(&mut self) {
        if self.asked.take().is_some() {
            self.found.clear();
        }
        (self.wanted, self.only, self.play) = (None, None, false);
    }

    /// Asks once nothing was typed for a moment.
    pub fn look(&mut self, ui: &mut Ui<'_>, shared: &Shared, browse: &Browse) {
        let words = self.typed.trim();
        // Only typing takes several steps.
        let typing = self.asked.as_ref().is_none_or(|asked| asked.words != words);
        if typing && self.asked.is_some() {
            self.only = None;
        }
        let question = Question {
            words: words.to_owned(),
            within: self.within(&browse.source).map(str::to_owned),
            filter: browse.applied_filter.clone(),
            limit: if self.only.is_some() { SEARCH_LIMIT } else { FEW },
        };
        let now = ui.elapsed();
        let since = match &self.wanted {
            Some((wanted, since)) if *wanted == question => *since,
            _ => now,
        };
        self.wanted = Some((question, since));
        let passed = now.saturating_sub(since);
        if typing && passed < PAUSE && !self.play {
            ui.request_repaint_after(PAUSE - passed);
            return;
        }
        self.ask(ui, shared);
    }

    fn ask(&mut self, ui: &Ui<'_>, shared: &Shared) {
        let Some((question, _)) = self.wanted.clone() else { return };
        if self.asked.as_ref() == Some(&question) && !self.found.is_new() {
            return;
        }
        self.asked = Some(question.clone());
        let request = self.found.begin();
        shared.call(
            ui,
            move |client| question.answer(client),
            move |model, ui, result| {
                let search = &mut model.search;
                if !search.found.is_latest(request) {
                    return;
                }
                search.found.finish(request, result.into());
                search.reading = None;
                if std::mem::take(&mut search.play) {
                    search.play_best(ui, &mut model.shared);
                }
            },
        );
    }

    /// Asks the same again, after the library changed.
    pub fn reload(&mut self) {
        self.found.reload();
    }

    /// Plays the best result, as soon as it is known.
    pub fn play_first(&mut self, ui: &Ui<'_>, shared: &mut Shared) {
        if self.is_settled() {
            self.play_best(ui, shared);
        } else {
            self.play = true;
        }
    }

    fn play_best(&self, ui: &Ui<'_>, shared: &mut Shared) {
        let Some(best) = self.found.value.as_ref().and_then(|found| found.groups.first()) else { return };
        match &best.items {
            Items::Songs(songs) => songs.play_from(ui, shared, 0),
            Items::Names(names) => {
                if let Some(source) = names.first().and_then(|named| best.kind.source(named)) {
                    shared.play_source(ui, &source);
                }
            }
        }
    }
}

/// Whether `words` say enough to search: two letters, or one where a letter is more than that.
fn is_enough(words: &str) -> bool {
    words.chars().nth(1).is_some() || words.chars().any(|letter| letter >= TELLING_FROM)
}

impl Question {
    fn answer(&self, client: &dyn Client) -> Result<Found, String> {
        #[derive(Deserialize)]
        struct Row {
            kind: Kind,
            total: usize,
            items: serde_json::Value,
        }
        let within = self.within.as_deref();
        let args = search_args(&self.words, within, &self.filter, self.limit, &["--group"]);
        let envelope = client.command(&args)?;
        let words = self.words.clone();
        if envelope.is_empty_result() {
            return Ok(Found { words, ..Found::default() });
        }
        let corrected = envelope.meta.corrected.clone();
        let source = Source::search(corrected.as_deref().unwrap_or(&words), within);
        let group = |row: Row| {
            let items = match row.kind {
                Kind::Songs | Kind::Lyrics => {
                    let songs: Vec<Track> = read(row.items)?;
                    Items::Songs(Box::new(Browse::of(source.clone(), &self.filter, songs)))
                }
                Kind::Artists | Kind::Albums | Kind::Playlists => Items::Names(read(row.items)?),
            };
            Ok(Group { kind: row.kind, total: row.total, items })
        };
        let groups = envelope.data::<Vec<Row>>()?.into_iter().map(group).collect::<Result<_, String>>()?;
        Ok(Found { words, corrected, groups })
    }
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_letter_is_enough_only_where_it_says_something() {
        assert!(["ab", "é1", "ح", "水", "a b"].into_iter().all(is_enough));
        assert!(!["", "a", "é", "7"].into_iter().any(is_enough));
    }
}
