//! What is said about a restart of the GUI, for a font and for an update.

use cpui::Ui;

use crate::text::{RESTART, RESTARTS};
use crate::theme::space;

/// `unsaved` is what the user typed, by its names.
pub fn loses(unsaved: &str) -> String {
    format!("When the GUI closes, this is lost: {unsaved}.")
}

/// Why it is needed, and the button. Returns whether it was pressed. `busy` while something is being saved.
pub fn restart_line(ui: &mut Ui<'_>, why: &str, busy: bool) -> bool {
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        ui.text(format_args!("{why} {RESTARTS}"));
        ui.button(RESTART).primary().disabled(busy).clicked()
    })
}
