//! What Home shows: the sections that `musicctl home` finds, and when they are read again.

use cpui::{Date, Ui};
use serde::Deserialize;
use serde::de::DeserializeOwned;
use serde_json::Value;

use super::activity::Entry;
use super::client::PlayingSource;
use super::collections::Album;
use super::library::{Playlist, Track};
use super::loaded::{Answer, Loaded, answer};
use super::shared::Shared;
use super::suggestions::{FIND, Suggestion, Suggestions};
use crate::args;
use crate::text::now;

/// Recommended songs that are older than this many seconds are replaced.
pub const OLD: f64 = 86_400.0;

/// The list that played last, and where it goes on.
#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Resume {
    /// What the list is called.
    pub title: String,
    /// `None` if that is gone or was never known.
    pub source: Option<PlayingSource>,
    /// Of the song.
    pub label: String,
    pub file: String,
    pub seconds: f64,
    pub tracks: usize,
    /// With this one.
    pub left: usize,
}

/// What a section consists of: this, and not its id, decides how it looks.
#[derive(Clone, Debug, PartialEq)]
pub enum Items {
    Resume(Resume),
    /// Playlists for a day, the newest first.
    Days(Vec<Playlist>),
    Suggestions(Vec<Suggestion>),
    Songs(Vec<Track>),
    Albums(Vec<Album>),
    Playlists(Vec<Playlist>),
}

#[derive(Clone, Debug, PartialEq)]
pub struct Section {
    pub id: String,
    pub title: String,
    /// Why it is here; may be empty.
    pub reason: String,
    /// When it was found, if that matters, in seconds since 1970.
    pub made: Option<f64>,
    /// The user has to allow it first.
    pub asks: bool,
    pub items: Items,
}

#[derive(Debug, Default, Deserialize)]
#[serde(from = "Answered")]
pub struct Page {
    pub greeting: String,
    pub sections: Vec<Section>,
    /// Songs in the library, and plays that are known.
    pub songs: usize,
    pub plays: usize,
}

#[derive(Default, Deserialize)]
#[serde(default)]
struct Answered {
    greeting: String,
    sections: Vec<Raw>,
    songs: usize,
    plays: usize,
}

#[derive(Default, Deserialize)]
#[serde(default)]
struct Raw {
    id: String,
    title: String,
    kind: String,
    reason: String,
    made: Option<f64>,
    asks: bool,
    items: Value,
}

impl From<Answered> for Page {
    fn from(it: Answered) -> Page {
        let sections = it.sections.into_iter().filter_map(Raw::read).collect();
        Page { greeting: it.greeting, sections, songs: it.songs, plays: it.plays }
    }
}

impl Raw {
    /// `None` for a kind of a newer musicctl, or items that are not of their kind.
    fn read(self) -> Option<Section> {
        let items = match self.kind.as_str() {
            "continue" => list(self.items).map(|mut all| Items::Resume(all.pop().unwrap_or_default())),
            "days" => list(self.items).map(Items::Days),
            "recommendations" => list(self.items).map(Items::Suggestions),
            "songs" => list(self.items).map(Items::Songs),
            "albums" => list(self.items).map(Items::Albums),
            "playlists" => list(self.items).map(Items::Playlists),
            _ => return None,
        };
        let items = items.inspect_err(|error| eprintln!("musicctl-gui: Home without {}: {error}", self.id));
        let Raw { id, title, reason, made, asks, .. } = self;
        Some(Section { id, title, reason, made, asks, items: items.ok()? })
    }
}

fn list<T: DeserializeOwned>(items: Value) -> serde_json::Result<Vec<T>> {
    serde_json::from_value(items)
}

#[derive(Default)]
pub struct Home {
    pub page: Loaded<Page>,
    /// Only the recommended songs are others: the rest stays as it is.
    only_found: bool,
    /// The day it was when that was looked at last.
    date: Option<Date>,
    /// The day on which songs were looked for by themselves: that happens once.
    tried: Option<Date>,
    /// It is shown now.
    here: bool,
    /// Music played since it was read.
    played: bool,
    /// The answer to whether songs may be recommended is being saved.
    pub answering: bool,
    /// The user has just allowed them, and waits for the first.
    just_allowed: bool,
}

impl Home {
    /// Reads it on the first day and each one after, and looks for new recommended songs if the user allowed
    /// that. For every frame; `here` tells whether it is shown.
    ///
    /// After a song was played it is read again when it is opened, not while somebody looks at it: nothing
    /// moves under the pointer.
    pub fn follow(&mut self, ui: &Ui<'_>, shared: &mut Shared, suggestions: &mut Suggestions, here: bool) {
        let today = Date::today();
        if self.date.replace(today).is_some_and(|before| before != today) {
            self.reload();
        }
        let came = here && !self.here;
        self.here = here;
        if !here {
            return;
        }
        if came && self.played {
            self.reload();
        }
        self.read(ui, shared);
        let ready = !self.page.loading && shared.offline.is_none() && !shared.jobs.runs(FIND);
        if ready && self.tried != Some(today) && self.is_old() {
            self.tried = Some(today);
            let job = Self::find(ui, shared, suggestions);
            if !std::mem::take(&mut self.just_allowed) {
                shared.jobs.began_by_itself(job);
            }
        }
    }

    fn read(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if !self.page.is_new() || self.page.loading {
            return;
        }
        self.played = false;
        let only_found = std::mem::take(&mut self.only_found);
        let request = self.page.begin();
        shared.call(
            ui,
            |client| answer(client.command(&args!["home"])),
            move |model, _, mut answer: Answer<Page>| {
                model.shared.reading.over();
                let slot = &mut model.home.page;
                let old = slot.value.take();
                answer.value = match (old, answer.value) {
                    (Some(old), Some(new)) if only_found => Some(with_found(old, new)),
                    (old, new) => new.or(old),
                };
                slot.finish(request, answer);
            },
        );
    }

    /// Reads all of it again.
    pub fn reload(&mut self) {
        self.only_found = false;
        self.page.reload();
    }

    /// Other songs were found: reads their section again.
    pub fn found(&mut self) {
        self.only_found |= !self.page.is_new();
        self.page.reload();
    }

    /// Music plays.
    pub fn played(&mut self) {
        self.played = true;
    }

    /// Whether music played since it was read, so that the list to go on with is another one.
    pub fn is_behind(&self) -> bool {
        self.played
    }

    /// `entry` ended: it may have changed the settings.
    pub fn outdated(&mut self, entry: &Entry) {
        if entry.has("config") {
            self.reload();
        }
    }

    /// Whether there are no recommended songs of today although there may be some.
    fn is_old(&self) -> bool {
        let sections = self.page.value.iter().flat_map(|page| &page.sections);
        sections.filter(|section| !section.asks).any(|section| match &section.items {
            Items::Suggestions(songs) => {
                songs.is_empty() || section.made.is_none_or(|made| now() - made > OLD)
            }
            _ => false,
        })
    }

    /// Looks for other songs than the last ones.
    pub fn find(ui: &Ui<'_>, shared: &mut Shared, suggestions: &mut Suggestions) -> u64 {
        suggestions.find(ui, shared, args!["--refresh-cache"])
    }

    /// Saves whether musicctl may ask YouTube Music for songs.
    pub fn allow(&mut self, ui: &Ui<'_>, shared: &Shared, allowed: bool) {
        (self.answering, self.just_allowed) = (true, allowed);
        let args = args!["config", "set", "--", "recommend.suggestions", allowed.to_string()];
        shared.call(
            ui,
            move |client| client.command(&args)?.data_or_problem::<Value>(),
            |model, _, result| {
                model.home.answering = false;
                model.home.reload();
                model.config_changed();
                if let Err(error) = result {
                    model.shared.error = Some(error);
                }
            },
        );
    }
}

/// `old` with the recommended songs of `new`.
fn with_found(old: Page, new: Page) -> Page {
    let is_found = |section: &Section| matches!(section.items, Items::Suggestions(_));
    if !old.sections.iter().any(is_found) {
        return new;
    }
    let mut found: Vec<_> = new.sections.into_iter().filter(is_found).collect();
    let keep = |section: Section| {
        if !is_found(&section) {
            return Some(section);
        }
        let place = found.iter().position(|other| other.id == section.id)?;
        Some(found.swap_remove(place))
    };
    Page { sections: old.sections.into_iter().filter_map(keep).collect(), ..old }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    fn page(sections: &Value) -> Page {
        serde_json::from_value(json!({"greeting": "Good evening", "songs": 3, "sections": sections})).unwrap()
    }

    fn ids(page: &Page) -> Vec<&str> {
        page.sections.iter().map(|section| section.id.as_str()).collect()
    }

    #[test]
    fn an_unknown_kind_is_skipped() {
        let page = page(&json!([
            {"id": "a", "title": "A", "kind": "holograms", "items": [1]},
            {"id": "b", "title": "B", "kind": "songs", "items": [{"file": "b.mp3"}]},
            {"id": "c", "title": "C", "kind": "songs", "items": [7]},
            {"id": "d", "title": "D", "kind": "albums", "items": [{"name": "d"}], "mood": "new"},
        ]));
        assert_eq!(ids(&page), ["b", "d"]);
    }

    #[test]
    fn a_refresh_changes_only_its_own_section() {
        let sections = |song: &str| {
            json!([
                {"id": "found", "kind": "recommendations", "items": [{"title": song}]},
                {"id": "new", "kind": "songs", "items": [{"title": song}]},
            ])
        };
        let both = with_found(page(&sections("old")), page(&sections("new")));
        let titles: Vec<_> = both
            .sections
            .iter()
            .map(|section| match &section.items {
                Items::Suggestions(songs) => songs[0].title.clone(),
                Items::Songs(songs) => songs[0].title.clone(),
                _ => unreachable!(),
            })
            .collect();
        assert_eq!((ids(&both), titles), (vec!["found", "new"], vec!["new".to_owned(), "old".into()]));
    }
}
