//! What was read from musicctl, or why it is not there.

use cpui::Ui;

use super::problem::problem;
use crate::state::loaded::Loaded;
use crate::theme::space;

/// Shows `slot`: what was read, or that it is loading, or why it failed.
pub fn loaded<T>(ui: &mut Ui<'_>, slot: &Loaded<T>, show: impl FnOnce(&mut Ui<'_>, &T)) {
    for text in slot.error.iter().chain(&slot.warnings) {
        problem(ui, text);
    }
    // What was read before stays while it is read again: nothing moves.
    if slot.loading && slot.value.is_none() {
        ui.row().gap(space::SMALL).items_center().children(|ui| {
            ui.spinner();
            ui.text("Loading…").muted();
        });
    }
    if let Some(value) = &slot.value {
        show(ui, value);
    }
}
