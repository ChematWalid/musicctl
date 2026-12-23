//! A song by name or link.

use cpui::{IconName, Ui};

use crate::args;
use crate::components::own_keys::take_keys;
use crate::state::shared::Shared;
use crate::theme::{size, space};

#[derive(Default)]
pub struct Add {
    pub(super) song: String,
    target: String,
}

impl Add {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        take_keys(); // a form, on a page about music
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
                let args = args!["add", format!("--playlist={}", self.target.trim()), "--", song.trim()];
                shared.run(ui, format!("Add {}", song.trim()), args);
            }
            ui.text("It is downloaded if it is not in your library yet.").muted().text_sm();
        });
    }
}
