//! How the list that is shown is sorted: a view, which is kept for each list.

use std::collections::HashSet;

use cpui::Ui;

use super::Browse;
use crate::args;
use crate::state::library::{self, Source};
use crate::state::message::message;
use crate::state::shared::Shared;
use crate::state::sorting::{self, Order, SortKey};

impl Browse {
    /// How the list is sorted.
    pub fn order(&self) -> Order {
        self.orders.get(&list_key(&self.source)).copied().unwrap_or_else(|| Order::first(&self.source))
    }

    /// Why the songs of a sorted playlist cannot be dragged.
    pub fn why_fixed(&self, shared: &Shared) -> Option<String> {
        let key = self.order().key;
        let movable = self.is_by_hand(shared) && self.applied_filter.is_empty();
        let by = key.name(&self.source).to_lowercase();
        (movable && key != SortKey::Own)
            .then(|| format!("Sorted by {by}. Switch to own order to move songs."))
    }

    /// Shows the list in `order`, which is kept for it. The playlist itself stays as it is.
    pub fn set_order(&mut self, order: Order) {
        let key = list_key(&self.source);
        if order == Order::first(&self.source) {
            self.orders.remove(&key);
        } else {
            self.orders.insert(key, order);
        }
        self.sort_again();
    }

    /// Keeps the order of the playlist `old` for its `new` name.
    pub fn rename(&mut self, old: &str, new: &str) {
        let key = |name: &str| list_key(&Source::Playlist(name.to_owned()));
        if let Some(order) = self.orders.remove(&key(old)) {
            self.orders.insert(key(new), order);
        }
    }

    /// Sorts what is shown; the selection stays on the same songs.
    fn sort_again(&mut self) {
        let index = |row: &usize| self.shown().get(*row).map(|t| t.index);
        let selected: HashSet<usize> = self.selection.iter().filter_map(index).collect();
        let cursor = self.selection.cursor.as_ref().and_then(index);
        self.sort();
        let rows = || self.shown().iter().enumerate();
        let selection = rows().filter(|(_, t)| selected.contains(&t.index)).map(|(row, _)| row).collect();
        let cursor = rows().find(|(_, t)| Some(t.index) == cursor).map(|(row, _)| row);
        (self.selection.rows, self.selection.cursor) = (selection, cursor);
    }

    pub(super) fn sort(&mut self) {
        let order = self.order();
        let Some(tracks) = &mut self.tracks.value else { return };
        if let Some(plays) = &self.plays.value {
            for track in tracks.iter_mut() {
                let known = plays.get(&track.file);
                (track.plays, track.last_played) = known.map_or((None, None), |&(n, at)| (Some(n), at));
            }
        }
        sorting::sort(tracks, order);
    }

    /// Reads how often songs were played, when that is not known or has changed.
    pub fn read_plays(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if !self.plays.is_new() || self.plays.loading {
            return;
        }
        let request = self.plays.begin();
        shared.call(ui, library::plays, move |model, _, result| {
            model.browse.plays.finish(request, result.into());
            model.browse.sort_again();
        });
    }

    /// Makes the order that is shown that of the playlist.
    pub fn save_order(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        if self.shown().is_sorted_by_key(|track| track.index) && !self.tracks.loading {
            message(ui, format_args!("{} is in this order already", self.source.title())).key("edit");
            self.set_order(Order::default());
            return;
        }
        let (Source::Playlist(name), Order { key, reversed }) = (&self.source, self.order()) else { return };
        let Some(id) = key.id() else { return };
        let mut args = args!["playlist", "sort"];
        args.extend(reversed.then(|| "--reverse".into()));
        args.extend(args!["--", name.as_str(), id]);
        let source = self.source.clone();
        shared.edit_then(
            ui,
            name,
            args,
            |name| format!("Saved this order in {name}"),
            move |model, _, _| {
                if model.browse.source == source {
                    model.browse.set_order(Order::default());
                }
            },
        );
    }
}

/// What the order of a list is kept under. All searches share one.
pub fn list_key(source: &Source) -> String {
    match source {
        Source::Library => "library".into(),
        Source::Playlist(name) => format!("playlist:{name}"),
        Source::Artist(name) => format!("artist:{name}"),
        Source::Album { artist, album } => format!("album:{artist}/{album}"),
        Source::Search(_) | Source::Within { .. } => "search".into(),
    }
}
