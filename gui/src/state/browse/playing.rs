//! Plays the tracks that are shown or selected.

use std::collections::BTreeSet;

use cpui::Ui;

use super::Browse;
use crate::args;
use crate::state::picked::{Named, Picked};
use crate::state::pipeline::{pick_each, quote};
use crate::state::shared::Shared;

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
        if let Some(songs) = self.picked() {
            shared.play(ui, args!["query", "--", format!("{} | play --background", songs.pipeline())]);
        }
    }

    /// The selected songs, in the order that is shown; `None` if none is.
    pub fn picked(&self) -> Option<Picked> {
        self.pick(&self.selection)
    }

    /// The same for these rows. `None` without songs, which would mean all.
    pub fn pick(&self, rows: &BTreeSet<usize>) -> Option<Picked> {
        let songs: Vec<Named> = rows.iter().filter_map(|&i| self.shown().get(i)).map(Named::from).collect();
        let order = self.order().stage();
        (!songs.is_empty()).then(|| Picked { source: self.source.clone(), order, songs })
    }

    /// Plays all that is shown, beginning at `row`.
    ///
    /// Of a whole playlist, `play` counts every line; a pipeline has only songs that are there. The file is
    /// told too: the list may have changed since it was read.
    pub fn play_from(&self, ui: &Ui<'_>, shared: &mut Shared, row: usize) {
        match self.shown().get(row) {
            Some(track) if track.missing => {
                let why = format!("The file of “{}” is gone, so it cannot be played.", track.label);
                shared.error = Some(why.into());
            }
            Some(track) => {
                if self.sortable().is_some() {
                    let song = format!("--song={}", track.file);
                    return self.play_list(ui, shared, &args!["--start", (row + 1).to_string(), song]);
                }
                let start = self.shown()[..=row].iter().filter(|t| !t.missing).count();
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
