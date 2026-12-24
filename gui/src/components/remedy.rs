//! Buttons for what the user can do about a problem.

use cpui::Ui;

use crate::state::problem::Action;
use crate::state::remedy::remedy;

/// A button for each of `actions` that leads somewhere, once.
pub fn remedies(ui: &mut Ui<'_>, actions: &[Action]) {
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
