//! What is off until the user wants it, with what is sent where.

use cpui::Ui;

use crate::state::setup::Choice;
use crate::theme::space;

/// Returns the name of a choice, and whether it is wanted now.
pub fn choices(ui: &mut Ui<'_>, choices: &[Choice], busy: bool) -> Option<(String, bool)> {
    let mut changed = None;
    for choice in choices {
        ui.key(&choice.name, |ui| {
            ui.column().w_fill().gap(space::TIGHT).children(|ui| {
                let mut on = choice.on == Some(true);
                let switch = ui.switch(&mut on, &choice.question);
                if switch.disabled(busy || !choice.problem.is_empty()).changed() {
                    changed = Some((choice.name.clone(), on));
                }
                ui.text(&choice.sends).muted().w_fill();
                if !choice.problem.is_empty() {
                    ui.text(format_args!("Not possible here: {}", choice.problem)).muted().text_sm().w_fill();
                }
            });
        });
    }
    changed
}
