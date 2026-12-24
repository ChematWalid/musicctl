//! A song by name or link.

use cpui::{IconName, Ui};

use crate::args;
use crate::components::own_keys::take_keys;
use crate::components::section::section;
use crate::screens::refused;
use crate::state::shared::Shared;
use crate::theme::{size, space};

#[derive(Default)]
pub struct Add {
    pub(super) song: String,
    target: String,
}

impl Add {
    /// It keeps the keys, as a form on a page about music.
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        take_keys();
        if let Some(song) = shared.waiting.given_back(&args!["add"]).and_then(|args| args.last().cloned()) {
            self.song = song;
        }
        ui.column().w_fill().max_w(size::FORM_SHORT).gap(space::MEDIUM).children(|ui| {
            let song = "“Artist - Title”, or a YouTube or Spotify link";
            let typed = ui
                .field("Song")
                .description(song)
                .children(|ui| ui.text_input(&mut self.song).aria_label("Song").w_fill().submitted());
            let names = shared.playlist_options();
            let mut created = None;
            ui.field("Playlist").children(|ui| {
                ui.combobox(&mut self.target, &names)
                    .creatable(&mut created)
                    .placeholder("Choose one, or type a new name")
                    .aria_label("Playlist")
                    .w_fill();
            });
            if let Some(name) = created {
                self.target = name;
            }
            if !self.target.is_empty() && !names.iter().any(|(name, _)| *name == self.target) {
                ui.text(format_args!("New playlist: {}", self.target)).muted().text_sm();
            }
            let ready = !self.song.trim().is_empty() && !self.target.trim().is_empty();
            let add = ui.button("Add").icon(IconName::Download).primary().disabled(!ready).clicked();
            if ready && (add || typed) {
                let song = std::mem::take(&mut self.song);
                shared.add_song(ui, song.trim(), self.target.trim());
            }
            ui.text("It is downloaded if it is not in your library yet.").muted().text_sm();
        });
        not_downloaded(ui, shared);
    }
}

/// The songs that were asked for and are not surely found, if there are any.
fn not_downloaded(ui: &mut Ui<'_>, shared: &mut Shared) {
    let songs = shared.refusals.list.clone();
    if songs.is_empty() {
        return;
    }
    let about = "Why, and the closest results of the search. Nothing is downloaded until you choose it.";
    section(ui, "Not downloaded", about, |ui| {
        refused::show(ui, shared, &songs.iter().collect::<Vec<_>>(), true);
    });
}
