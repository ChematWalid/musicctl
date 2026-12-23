//! That musicctl reads the library, and how far it is.

use cpui::Ui;

use crate::state::reading::Progress;
use crate::text::grouped;
use crate::theme::space;

/// A line for whatever waits for the songs: how far the reading is, or that something loads.
pub fn waiting(ui: &mut Ui<'_>, reading: Option<Progress>) {
    ui.row().gap(space::SMALL).items_center().children(|ui| {
        ui.spinner();
        let text = match reading {
            Some(Progress { done, total }) => {
                let (done, total) = (grouped(done), grouped(total));
                format!("Reading your library: {done} of {total} songs. This happens once.")
            }
            None => "Loading…".to_owned(),
        };
        ui.text(&text).muted().tabular_nums(true);
    });
}
