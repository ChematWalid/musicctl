//! What is off until the user wants it, with what is sent where.

use cpui::Ui;

use crate::components::counting_settings::COUNTING;
use crate::components::daily_settings::DAILY;
use crate::components::offer_counting::no_counting;
use crate::state::options::Options;
use crate::state::setup::Choice;
use crate::theme::space;

/// The choice that needs a system with timers.
const COUNT_PLAYS: &str = "count_plays";
/// The setting of the choice "recommendations".
const SUGGESTIONS: &str = "recommend.suggestions";

/// What is on, as a statement in the words of Settings. One that Settings does not have is its question.
pub fn is_on(choice: &Choice, options: Option<&Options>) -> String {
    let name = match choice.name.as_str() {
        COUNT_PLAYS => Some(COUNTING),
        "daily" => Some(DAILY),
        "recommendations" => options.and_then(|it| it.get(SUGGESTIONS)).map(|it| it.label.as_str()),
        _ => None,
    };
    format!("On: {}", name.unwrap_or(&choice.question))
}

/// Returns the name of a choice, and whether it is wanted now.
pub fn choices(
    ui: &mut Ui<'_>,
    choices: &[Choice],
    without_timers: bool,
    busy: bool,
) -> Option<(String, bool)> {
    let mut changed = None;
    for choice in choices {
        if without_timers && choice.name == COUNT_PLAYS {
            no_counting(ui);
            continue;
        }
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
