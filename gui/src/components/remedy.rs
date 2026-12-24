//! Buttons for what the user can do about a problem.

use cpui::Ui;

use crate::state::problem::Action;
use crate::state::remedy::{LOOK_AGAIN, remedy};
use crate::theme::space;

/// A button for each of `actions` that leads somewhere, once.
pub fn remedies(ui: &mut Ui<'_>, actions: &[Action]) {
    if let [action] = actions
        && action.is_missing_disk()
    {
        return for_missing_disk(ui, *action);
    }
    let mut found: Vec<_> = Vec::new();
    for way in actions.iter().filter_map(|action| remedy(*action)) {
        if !found.contains(&way) {
            found.push(way);
        }
    }
    for (name, command) in found {
        if ui.button(name).outline().small().clicked() {
            ui.trigger(command);
        }
    }
}

/// To look again is what helps most; the other way may lead to an empty library.
fn for_missing_disk(ui: &mut Ui<'_>, action: Action) {
    ui.row().gap(space::SMALL).children(|ui| {
        if ui.button(LOOK_AGAIN.0).primary().small().clicked() {
            ui.trigger(LOOK_AGAIN.1);
        }
        if let Some((name, command)) = remedy(action)
            && ui.button(name).ghost().small().clicked()
        {
            ui.trigger(command);
        }
    });
}
