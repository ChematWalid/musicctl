//! What is off until the user wants it, with what is sent where.

use cpui::Ui;

use crate::components::counting_settings::COUNTING;
use crate::components::daily_settings::DAILY;
use crate::state::setup::Choice;
use crate::theme::space;

/// What Settings calls the choices, by their names.
pub const RECOMMENDATIONS: &str = "Show songs that you do not have yet";
const NAMES: [(&str, &str); 3] =
    [("count_plays", COUNTING), ("daily", DAILY), ("recommendations", RECOMMENDATIONS)];

/// What is on, as a statement. One that Settings does not have is its question.
pub fn is_on(choice: &Choice) -> String {
    let name = NAMES.iter().find(|(name, _)| *name == choice.name).map(|(_, words)| *words);
    format!("On: {}", name.unwrap_or(&choice.question))
}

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
