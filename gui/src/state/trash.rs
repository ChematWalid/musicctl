//! The songs that went out of the library: only the user deletes them for good.

use cpui::Ui;
use serde::Deserialize;

use super::shared::Shared;
use crate::args;
use crate::text::{bytes, count_tracks};

/// Songs that went out of the library with a daily playlist, or as duplicates.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Deserialize)]
#[serde(default)]
pub struct Trash {
    pub songs: usize,
    pub size: u64,
    /// To empty it makes room for songs.
    pub same_disk: bool,
}

impl Shared {
    /// Asks before all of `trash` is deleted.
    pub fn ask_to_empty_trash(&mut self, ui: &mut Ui<'_>, trash: Trash) {
        let title = format!("Delete {} for good?", count_tracks(trash.songs));
        let text = format!(
            "This frees {}. Until now, the songs in the trash can be brought back; then no longer.",
            bytes(trash.size)
        );
        self.ask(ui, title, text, "Delete for good", |model, ui| {
            model.shared.act_then(ui, args!["library", "empty-trash"], "The trash is empty", |model, _| {
                model.setup.folders.reload();
            });
        });
    }
}
