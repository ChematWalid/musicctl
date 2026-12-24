//! The disk of the library is not there: it is looked for until it is, or the user begins anew.

use std::time::{Duration, Instant};

use cpui::Ui;

use super::model::Model;
use super::shared::Shared;
use crate::args;

const LOOK_AGAIN: Duration = Duration::from_secs(5);
const BEGINS_ANEW: &str = "musicctl begins with an empty library here, and the next sync downloads the songs again. \
    Nothing is changed on the disk that is not connected.";

impl Model {
    /// The list of the playlists tells, as it needs both folders. When it is back, everything is read again.
    pub(super) fn look_for_disk(&mut self, ui: &mut Ui<'_>) {
        if self.shared.playlists.loading {
            return;
        }
        let error = self.shared.playlists.error.as_ref();
        if !error.is_some_and(|error| error.action.is_missing_disk()) {
            if self.missing_disk.take().is_some() {
                self.library_changed();
            }
            return;
        }
        if self.missing_disk.get_or_insert_with(Instant::now).elapsed() >= LOOK_AGAIN {
            self.missing_disk = Some(Instant::now());
            self.shared.stale = true;
        }
        ui.request_repaint_after(LOOK_AGAIN);
    }
}

impl Shared {
    /// Asks before the library goes on in an empty folder.
    pub fn keep_library(&mut self, ui: &mut Ui<'_>) {
        self.ask(ui, "Use the empty folder?", BEGINS_ANEW, "Use the empty folder", |model, ui| {
            model.shared.act(ui, args!["library", "keep"], "The library begins in this folder");
        });
    }
}
