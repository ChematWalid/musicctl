//! The search while typing: when it asks, and what it found.

mod found;

use std::time::Duration;

use cpui::Ui;

pub use self::found::{Found, Group, Items, Kind, Named};
use self::found::{Question, find};
use crate::state::browse::Browse;
use crate::state::library::{SEARCH_LIMIT, Source};
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;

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

impl Search {
    /// Continues with what the window showed last.
    pub fn new(source: &Source) -> Search {
        Search { typed: source.words().unwrap_or_default().to_owned(), ..Search::default() }
    }

    /// Another list is opened: what was typed for the last one is over.
    pub fn follow(&mut self, source: &Source) {
        let mut found = std::mem::take(&mut self.found);
        found.clear(); // and does not take an answer that is still to come
        *self = Search { found, reading: self.reading, ..Search::new(source) };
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
            move |client| find(client, &question),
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_letter_is_enough_only_where_it_says_something() {
        assert!(["ab", "é1", "ح", "水", "a b"].into_iter().all(is_enough));
        assert!(!["", "a", "é", "7"].into_iter().any(is_enough));
    }
}
