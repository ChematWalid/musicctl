//! The tracks that are shown and those that are selected.

mod editing;
mod ordering;
mod playing;
mod selected;

use std::collections::{BTreeMap, BTreeSet};
use std::sync::Arc;

use cpui::Ui;

pub use self::ordering::list_key;
pub use self::selected::Selected;
use super::collections::About;
use super::filter::{Facets, Filter};
use super::library::{self, Amount, Details, Listing, Playlist, Plays, Source, Track};
use super::loaded::Loaded;
use super::problem::Problem;
use super::shared::Shared;
use super::sorting::{Order, SortKey};

pub struct Browse {
    /// What is shown; `filter` is only what is chosen, and `applied_filter` is on.
    pub source: Source,
    pub applied_filter: String,
    pub filter: Filter,
    /// Why the chosen filter was not applied.
    pub filter_error: Option<String>,
    /// How much `source` has without the filter.
    pub whole: Amount,
    pub facets: Facets,
    pub tracks: Loaded<Vec<Track>>,
    /// More about the artist or album that is shown.
    pub about: Option<About>,
    /// Rows, from 0.
    pub selection: BTreeSet<usize>,
    /// The row that the keyboard is on.
    pub cursor: Option<usize>,
    /// The orders that were chosen, by [`list_key`].
    pub orders: BTreeMap<String, Order>,
    pub plays: Loaded<Plays>,
    /// What to select once the tracks were read again.
    awaited: Option<Awaited>,
    /// The filter of the last request.
    asked_filter: String,
    pub details: Loaded<Details>,
    /// File whose details are wanted.
    pub inspected: String,
}

/// What is to be selected in a list that is being read.
enum Awaited {
    /// These rows: the songs were moved there.
    Rows(BTreeSet<usize>),
    /// These songs, wherever they are now.
    Songs(Arc<Selected>),
}

impl Default for Browse {
    fn default() -> Self {
        Browse {
            source: Source::Library,
            applied_filter: String::new(),
            filter: Filter::default(),
            filter_error: None,
            whole: Amount::default(),
            facets: Facets::default(),
            tracks: Loaded::default(),
            about: None,
            selection: BTreeSet::new(),
            cursor: None,
            orders: BTreeMap::new(),
            plays: Loaded::default(),
            awaited: None,
            asked_filter: String::new(),
            details: Loaded::default(),
            inspected: String::new(),
        }
    }
}

impl Browse {
    /// Begins with `source`, which is read once Tarab answers.
    pub fn new(source: Source, orders: BTreeMap<String, Order>) -> Browse {
        Browse { source, orders, ..Browse::default() }
    }

    /// Shows `tracks`, which are some of those of `source` that pass `filter`.
    pub fn of(source: Source, filter: &str, tracks: Vec<Track>) -> Browse {
        let mut browse = Browse { source, applied_filter: filter.to_owned(), ..Browse::default() };
        let request = browse.tracks.begin();
        browse.tracks.finish(request, Ok::<_, Problem>(tracks).into());
        browse
    }

    /// Shows all of `source`: a filter belongs to the list that it was typed for.
    pub fn open(&mut self, ui: &Ui<'_>, shared: &Shared, source: Source) {
        if source == self.source {
            self.reload(ui, shared);
            return;
        }
        self.open_as(ui, shared, source, Filter::default(), None);
    }

    /// Shows what passes `filter` in `source`, with these songs selected.
    ///
    /// Another search begins with its best match.
    pub fn open_as(
        &mut self,
        ui: &Ui<'_>,
        shared: &Shared,
        source: Source,
        filter: Filter,
        selection: Option<Arc<Selected>>,
    ) {
        self.source = source;
        if self.source.words().is_some() {
            self.orders.remove(&list_key(&self.source));
        }
        self.cursor = None;
        let expression = filter.expression();
        self.filter = filter;
        self.applied_filter.clear();
        self.filter_error = None;
        (self.whole, self.facets) = (Amount::default(), Facets::default());
        self.tracks.clear();
        self.about = None;
        self.selection.clear();
        self.awaited = selection.map(Awaited::Songs);
        self.details.clear();
        self.inspected.clear();
        self.load(ui, shared, expression);
    }

    /// Narrows the list to what passes the chosen filter.
    pub fn apply_filter(&mut self, ui: &Ui<'_>, shared: &Shared) {
        self.filter_error = None;
        self.load(ui, shared, self.filter.expression());
    }

    /// Shows the whole list again.
    pub fn clear_filter(&mut self, ui: &Ui<'_>, shared: &Shared) {
        self.filter = Filter::default();
        self.apply_filter(ui, shared);
    }

    fn load(&mut self, ui: &Ui<'_>, shared: &Shared, filter: String) {
        self.asked_filter.clone_from(&filter);
        let request = self.tracks.begin();
        let (source, wanted) = (self.source.clone(), filter.clone());
        shared.call(
            ui,
            move |client| library::listing(client, &source, &wanted),
            move |model, ui, result| model.browse.receive(ui, &model.shared, request, filter, result),
        );
    }

    /// Reads what is shown again.
    pub fn reload(&mut self, ui: &Ui<'_>, shared: &Shared) {
        self.load(ui, shared, self.asked_filter.clone());
        if !self.inspected.is_empty() {
            self.inspect(ui, shared, self.inspected.clone());
        }
    }

    /// With a mistake in a new filter, the list stays as it is.
    fn receive(
        &mut self,
        ui: &Ui<'_>,
        shared: &Shared,
        request: u64,
        filter: String,
        result: Result<Listing, Problem>,
    ) {
        if !self.tracks.is_latest(request) {
            return;
        }
        let before = self.tracks.value.take();
        let result = match (result, &before) {
            (Ok(listing), _) => {
                (self.applied_filter, self.whole) = (filter, listing.whole);
                (self.about, self.facets) = (listing.about, listing.facets);
                Ok(listing.tracks)
            }
            (Err(error), before) if filter != self.applied_filter => {
                self.filter_error = Some(error.text);
                match before {
                    Some(tracks) => Ok(tracks.clone()),
                    None => return self.load(ui, shared, self.applied_filter.clone()),
                }
            }
            (Err(error), _) => Err(error),
        };
        self.asked_filter.clone_from(&self.applied_filter);
        self.tracks.finish(request, result.into());
        self.sort();
        self.follow_songs(&before.unwrap_or_default());
    }

    /// Keeps the selection on the songs that it was on in `before`.
    fn follow_songs(&mut self, before: &[Track]) {
        let tracks = self.tracks.value.as_deref().unwrap_or_default();
        let follow = |rows: &BTreeSet<usize>| Selected::of(before, rows).rows_in(tracks);
        self.cursor = follow(&self.cursor.into_iter().collect()).first().copied();
        self.selection = match self.awaited.take() {
            Some(Awaited::Rows(rows)) => rows.into_iter().filter(|&i| i < tracks.len()).collect(),
            Some(Awaited::Songs(selected)) => selected.rows_in(tracks),
            None => follow(&self.selection),
        };
        if self.selection.is_empty() {
            self.details.clear();
            self.inspected.clear();
        }
    }

    /// Reads the tags and lyrics of `file`.
    pub fn inspect(&mut self, ui: &Ui<'_>, shared: &Shared, file: String) {
        self.inspected.clone_from(&file);
        shared.load(
            ui,
            &mut self.details,
            |model| &mut model.browse.details,
            move |c| library::show(c, &file),
        );
    }

    /// The tracks that are shown, as far as they were read.
    pub fn shown(&self) -> &[Track] {
        self.tracks.value.as_deref().unwrap_or_default()
    }

    pub fn selected(&self) -> Vec<&Track> {
        self.selection.iter().filter_map(|&i| self.shown().get(i)).collect()
    }

    /// The playlist whose order the table shows.
    pub fn sortable(&self) -> Option<&str> {
        match &self.source {
            Source::Playlist(name) if self.applied_filter.is_empty() && self.order().key == SortKey::Own => {
                Some(name)
            }
            _ => None,
        }
    }

    /// The same, if nothing but the user gives it its order.
    pub fn movable(&self, shared: &Shared) -> Option<&str> {
        self.sortable().filter(|_| self.is_by_hand(shared))
    }

    /// Whether it is a playlist that nothing but the user fills.
    pub fn is_by_hand(&self, shared: &Shared) -> bool {
        let Source::Playlist(name) = &self.source else { return false };
        let filled = |playlist: &Playlist| playlist.name == *name && playlist.refusal().is_some();
        !shared.known_playlists().iter().any(filled)
    }

    /// The filter that is on, also while another one is being written.
    pub fn filter_on(&self) -> Filter {
        match self.filter.expression() == self.applied_filter {
            true => self.filter.clone(),
            false => Filter::written(self.applied_filter.clone()),
        }
    }

    /// Whether its playlist was deleted or renamed.
    pub fn is_gone(&self, shared: &Shared) -> bool {
        match self.source.playlist() {
            Some(name) if !shared.stale && !shared.playlists.loading => {
                let known = shared.playlists.value.as_ref();
                known.is_some_and(|playlists| playlists.iter().all(|p| p.name != name))
            }
            _ => false,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    impl Browse {
        pub fn select<const N: usize>(&mut self, rows: [usize; N]) {
            self.selection = rows.into();
        }
    }
}
