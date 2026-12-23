//! Plays the tracks that are shown or selected.

use cpui::Ui;

use super::Browse;
use crate::args;
use crate::state::pipeline::{pick, pick_each, quote};
use crate::state::queue::{Place, Queue};
use crate::state::shared::Shared;
use crate::text::count_tracks;

impl Browse {
    /// Plays all that is shown.
    pub fn play_all(&self, ui: &Ui<'_>, shared: &mut Shared) {
        self.play_list(ui, shared, &[]);
    }

    /// Plays all that is shown in random order, and turns that on for the player.
    pub fn shuffle(&self, ui: &Ui<'_>, shared: &mut Shared) {
        self.play_list(ui, shared, &args!["--shuffle=on"]);
    }

    /// Plays the selected songs: several alone, one and then the rest of the list.
    pub fn play_selected(&self, ui: &Ui<'_>, shared: &mut Shared) {
        match self.selection.iter().collect::<Vec<_>>()[..] {
            [] => {}
            [&row] => self.play_from(ui, shared, row),
            _ => self.play_only(ui, shared),
        }
    }

    /// Plays the selected songs and nothing after them.
    pub fn play_only(&self, ui: &Ui<'_>, shared: &mut Shared) {
        if let Some((songs, _)) = self.selected_songs() {
            shared.play(ui, args!["query", "--", format!("{songs} | play --background")]);
        }
    }

    /// Plays the selected songs after the one in the player.
    pub fn enqueue(&self, ui: &Ui<'_>, shared: &Shared, place: Place) {
        if let Some((songs, what)) = self.selected_songs() {
            Queue::add(ui, shared, &songs, &what, place);
        }
    }

    /// The pipeline that picks the selected songs, and what to call them.
    fn selected_songs(&self) -> Option<(String, String)> {
        let selected = self.selected();
        let files: Vec<_> = selected.iter().map(|t| t.file.clone()).collect();
        let what = match selected.as_slice() {
            [] => return None, // no files would mean all tracks
            [track] => track.title.clone(),
            tracks => count_tracks(tracks.len()),
        };
        Some((pick(&self.source, &files) + &self.order().stage(), what))
    }

    /// Plays all that is shown, beginning at `row`.
    pub fn play_from(&self, ui: &Ui<'_>, shared: &mut Shared, row: usize) {
        match self.shown().get(row) {
            Some(track) if track.missing => {
                let why = format!("The file of “{}” is gone, so it cannot be played.", track.label);
                shared.error = Some(why);
            }
            Some(track) => {
                // Of a whole playlist, `play` counts every line; a pipeline has only songs that are there.
                if self.sortable().is_some() {
                    return self.play_list(ui, shared, &args!["--start", (row + 1).to_string()]);
                }
                let start = self.shown()[..=row].iter().filter(|t| !t.missing).count();
                // The file too: plays may have changed the order since it was read.
                let options = args!["--start", start.to_string(), "--song", quote(&track.file)];
                self.play_list(ui, shared, &options);
            }
            None => {}
        }
    }

    /// Plays all that is shown, with more `options` of `play`.
    fn play_list(&self, ui: &Ui<'_>, shared: &mut Shared, options: &[String]) {
        if self.shown().is_empty() {
            return;
        }
        let play = [args!["play", "--background"], options.to_vec()].concat();
        shared.play(
            ui,
            match self.sortable() {
                Some(name) => [play, args!["--", name]].concat(),
                None => {
                    let songs = pick_each(&self.source, &self.shown_files());
                    args!["query", "--", format!("{songs}{} | {}", self.order().stage(), play.join(" "))]
                }
            },
        );
    }

    /// The files that make the list, by name only where a filter is on: none stand for the whole
    /// source, which needs no long command line.
    fn shown_files(&self) -> Vec<String> {
        match self.applied_filter.is_empty() {
            true => Vec::new(),
            false => self.shown().iter().map(|t| t.file.clone()).collect(),
        }
    }
}
