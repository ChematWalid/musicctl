//! What was read from musicctl, or why it is not there.

use cpui::Ui;

use super::problem::{problem, problem_with_help};
use super::reading::waiting;
use super::remedy::remedies;
use crate::state::loaded::Loaded;
use crate::state::reading::Progress;

/// Shows `slot`: what was read, or that it is loading, or why it failed.
pub fn loaded<T>(ui: &mut Ui<'_>, slot: &Loaded<T>, show: impl FnOnce(&mut Ui<'_>, &T)) {
    loaded_from_library(ui, slot, None, show);
}

/// The same for what musicctl knows only after `reading` the files of the library.
///
/// What was read before stays while it is read again: nothing moves.
pub fn loaded_from_library<T>(
    ui: &mut Ui<'_>,
    slot: &Loaded<T>,
    reading: Option<Progress>,
    show: impl FnOnce(&mut Ui<'_>, &T),
) {
    if let Some(error) = &slot.error {
        problem_with_help(ui, error);
    }
    for text in &slot.warnings {
        problem(ui, text);
    }
    remedies(ui, &slot.actions);
    if slot.loading && slot.value.is_none() {
        waiting(ui, reading);
    }
    if let Some(value) = &slot.value {
        show(ui, value);
    }
}
