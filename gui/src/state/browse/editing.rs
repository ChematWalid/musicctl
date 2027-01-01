//! What the selected tracks are to playlists: added, removed, moved.

use cpui::Ui;

use super::{Awaited, Browse};
use crate::args;
use crate::state::library::Source;
use crate::state::model::Model;
use crate::state::pipeline::move_target;
use crate::state::playlists::Target;
use crate::state::selection::Selected;
use crate::state::shared::Shared;
use crate::text::count_tracks;

impl Browse {
    /// Where "up" and "down" put the selected rows; `None` at the ends.
    pub fn gaps(&self) -> (Option<usize>, Option<usize>) {
        let count = self.shown().len();
        let first = self.selection.first().and_then(|first| first.checked_sub(1));
        let last = self.selection.last().map(|last| last + 2).filter(|&gap| gap <= count);
        (first, last)
    }

    /// Whether the positions of the entries are those that the playlist has now.
    pub(super) fn is_settled(&self, shared: &Shared) -> bool {
        !shared.editing && !shared.stale && !self.tracks.loading
    }

    /// Takes the selected entries out of the playlist; that can be undone.
    pub fn remove(&self, ui: &Ui<'_>, shared: &mut Shared) {
        let Source::Playlist(name) = &self.source else { return };
        if !self.is_settled(shared) {
            return;
        }
        let tracks = self.selected();
        let what = match tracks.as_slice() {
            [] => return,
            [track] => format!("“{}”", track.label),
            tracks => count_tracks(tracks.len()),
        };
        let mut args = args!["playlist", "drop", "--", name.as_str()];
        args.extend(tracks.iter().map(|t| t.index.to_string()));
        let done = format!("Removed {what} from {name}");
        shared.edit_then(ui, name, args, |_| done, self.deselect());
    }

    /// For what is done with the selected entries so that they are gone.
    pub(super) fn deselect(&self) -> impl FnOnce(&mut Model, &mut Ui<'_>, String) + Send + use<> {
        let source = self.source.clone();
        move |model, _, _| {
            if model.browse.source == source {
                model.browse.selection.clear();
            }
        }
    }

    /// Moves the selected entries to another playlist.
    pub fn move_selected_into(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, target: Target) {
        if let Source::Playlist(name) = self.source.clone() {
            let entries = Selected::of(self.shown(), &self.selection);
            self.move_into(ui, shared, (&name, &entries), target, None);
        }
    }

    /// Moves the selected entries before the row `gap`.
    pub fn move_selected(&mut self, ui: &Ui<'_>, shared: &mut Shared, gap: usize) {
        self.move_to_gap(ui, shared, &self.positions(), gap);
    }

    /// Moves the selected entries to a position that the user types.
    pub fn move_to_typed(&self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let first = self.selection.first().map_or(String::new(), |i| (i + 1).to_string());
        shared.prompt(ui, "Move songs", "New position", first, "Move", |model, ui, to| {
            let (browse, shared) = (&mut model.browse, &mut model.shared);
            let positions = browse.positions();
            let last = browse.shown().len() + 1 - positions.len().max(1);
            match to.parse::<usize>() {
                Ok(to) if (1..=last).contains(&to) => browse.move_to(ui, shared, &positions, to),
                _ => shared.error = Some(format!("The new position is a number from 1 to {last}.").into()),
            }
        });
    }

    /// Of the selected entries in the playlist, from 1.
    fn positions(&self) -> Vec<usize> {
        self.selected().iter().map(|t| t.index).collect()
    }

    /// Moves the entries at `positions` before the row `gap`.
    pub fn move_to_gap(&mut self, ui: &Ui<'_>, shared: &mut Shared, positions: &[usize], gap: usize) {
        if let Some(to) = move_target(positions, gap) {
            self.move_to(ui, shared, positions, to);
        }
    }

    fn move_to(&mut self, ui: &Ui<'_>, shared: &mut Shared, positions: &[usize], to: usize) {
        let Some(name) = self.movable(shared).map(str::to_owned) else { return };
        let is_there = positions.iter().enumerate().all(|(i, &position)| position == to + i);
        if is_there || !self.is_settled(shared) {
            return;
        }
        let mut args = args!["playlist", "move", format!("--to={to}"), "--", name.as_str()];
        args.extend(positions.iter().map(ToString::to_string));
        let rows = (to - 1..to - 1 + positions.len()).collect();
        let done = format!("Moved {} in {name}", count_tracks(positions.len()));
        let source = self.source.clone();
        let select = move |model: &mut Model, _: &mut Ui<'_>, _| {
            if model.browse.source == source {
                model.browse.awaited = Some(Awaited::Rows(rows));
            }
        };
        shared.edit_then(ui, &name, args, |_| done, select);
    }

    /// Lets a sync remove the selected tracks again.
    pub fn unpin(&self, ui: &Ui<'_>, shared: &mut Shared) {
        let Source::Playlist(name) = &self.source else { return };
        for track in self.selected().iter().filter(|t| t.pinned) {
            let done = format!("A sync may remove “{}” now", track.label);
            shared.act(ui, args!["unpin", "--", name.as_str(), track.file.as_str()], done);
        }
    }
}
