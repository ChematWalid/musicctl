//! Buttons for what the user can do about a problem.

use cpui::Ui;

use crate::state::problem::{Action, Lead};
use crate::state::remedy::{HasRemedy, Way, own_way, ways};
use crate::theme::space;

/// The buttons for what `about` leads to: its own setting or folder, or what its action says.
pub fn helps(ui: &mut Ui<'_>, about: &impl HasRemedy) {
    let why = about.problem();
    let Some(name) = own_way(&why) else { return remedies(ui, &[why.action]) };
    if ui.button(name).outline().small().clicked() {
        Lead::Page.set(&why);
        ui.trigger(Lead::Page);
    }
}

/// A button for each way that `actions` lead to, once. The best comes first, and stands out if the others are only
/// for some: without its disk, another folder may be an empty library.
pub fn remedies(ui: &mut Ui<'_>, actions: &[Action]) {
    let mut found: Vec<Way> = Vec::new();
    for way in actions.iter().flat_map(|action| ways(*action)) {
        if !found.contains(way) {
            found.push(*way);
        }
    }
    if found.is_empty() {
        return;
    }
    let is_disk = actions.iter().any(|action| action.is_missing_disk());
    ui.flow().gap(space::SMALL).children(|ui| {
        for (i, (name, command)) in found.into_iter().enumerate() {
            let button = ui.button(name).small();
            let button = match (i, is_disk) {
                (0, true) => button.primary(),
                (_, true) => button.ghost(),
                _ => button.outline(),
            };
            if button.clicked() {
                ui.trigger(command);
            }
        }
    });
}
