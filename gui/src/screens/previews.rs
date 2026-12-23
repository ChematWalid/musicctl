//! Asking for what a button would change, and showing it below.

use cpui::Ui;

use crate::components::change_summary::change_summary;
use crate::components::preview_button::preview_button;
use crate::state::shared::Shared;

/// Beside the button `name`, which runs `args`.
pub fn offer(ui: &mut Ui<'_>, shared: &mut Shared, name: &str, args: &[String], disabled: bool) {
    let looks = shared.preview.of(args).is_some_and(|changes| changes.loading);
    if preview_button(ui, name, disabled || looks) {
        shared.preview(ui, name, args.to_vec());
    }
}

/// What was found about `args`, if that was asked for last.
pub fn show(ui: &mut Ui<'_>, shared: &Shared, args: &[String]) {
    if let Some(changes) = shared.preview.of(args) {
        change_summary(ui, changes);
    }
}
