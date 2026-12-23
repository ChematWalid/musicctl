//! What the selected tracks are to playlists: added, removed, moved.

use cpui::Ui;

use super::Browse;
use crate::args;
use crate::state::library::Source;
use crate::state::pipeline::{move_target, pick, quote};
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

    /// Adds the selected tracks to the playlist `target`.
    pub fn add(&self, ui: &Ui<'_>, shared: &mut Shared, target: &str) {
        let files: Vec<_> = self.selected().iter().map(|t| t.file.clone()).collect();
        if files.is_empty() {
            return; // no files would mean all tracks
        }
        let pipeline = format!("{} | add -- {}", pick(&self.source, &files), quote(target));
        shared.edit(ui, target, args!["query", "--", pipeline], format!("Added to {target}"));
    }

    /// Adds the selected tracks to a playlist that the user names.
    pub fn add_to_new(&self, ui: &mut Ui<'_>, shared: &mut Shared) {
        shared.prompt(ui, "New playlist", "Name", "", "Create", |model, ui, name| {
            model.browse.add(ui, &mut model.shared, &name);
        });
    }

    /// Asks, then takes the selected entries out of the playlist.
    pub fn remove(&self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let Source::Playlist(name) = &self.source else { return };
        let tracks = self.selected();
        let what = match tracks.as_slice() {
            [] => return,
            [track] => format!("“{}”", track.label),
            tracks => count_tracks(tracks.len()),
        };
        let done = format!("Removed {what} from {name}");
        let mut args = args!["playlist", "drop", "--", name.as_str()];
        args.extend(tracks.iter().map(|t| t.index.to_string()));
        let asked: Vec<_> = tracks.iter().map(|t| (t.index, t.file.clone())).collect();
        let playlist = name.clone();
        shared.ask(
            ui,
            format!("Remove from {name}?"),
            // Starts with an English word, so that an Arabic title does not turn it right to left.
            format!("Takes {what} out of this playlist. The audio files stay in the library."),
            "Remove",
            move |model, ui| {
                // A sync may have moved other tracks to these positions while the question was open.
                let shown = model.browse.shown();
                let there = |(index, file): &(usize, String)| {
                    shown.iter().any(|t| t.index == *index && t.file == *file)
                };
                if !asked.iter().all(there) {
                    model.shared.error = Some(format!("{playlist} has changed. Nothing was removed."));
                    return;
                }
                model.browse.selection.clear();
                model.shared.edit(ui, &playlist, args, done);
            },
        );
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
                _ => shared.error = Some(format!("The new position is a number from 1 to {last}.")),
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
        let Some(name) = self.sortable().map(str::to_owned) else { return };
        if positions.is_empty() || shared.editing {
            return;
        }
        let mut args = args!["playlist", "move", format!("--to={to}"), "--", name.as_str()];
        args.extend(positions.iter().map(ToString::to_string));
        let rows = (to - 1..to - 1 + positions.len()).collect();
        let done = format!("Moved {} in {name}", count_tracks(positions.len()));
        shared.edit_then(ui, &name, args, done, |model, _, _| model.browse.moved = Some(rows));
    }

    /// Lets a sync remove the selected tracks again.
    pub fn unpin(&self, ui: &Ui<'_>, shared: &mut Shared) {
        let Source::Playlist(name) = &self.source else { return };
        for track in self.selected().iter().filter(|t| t.pinned) {
            let done = format!("Unpinned “{}”", track.label);
            shared.act(ui, args!["unpin", "--", name.as_str(), track.file.as_str()], done);
        }
    }
}
