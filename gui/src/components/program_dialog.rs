//! The offer to install a program, for something that needs it.

use cpui::Ui;

use super::problem::problem;
use super::setup::programs::steps;
use crate::components::own_keys::take_keys;
use crate::state::waiting::{PROGRAM, Waiting};
use crate::theme::space;

pub enum ProgramOffer {
    Install,
    NotNow,
    Copy(String),
}

/// Open after `ui.open_dialog(PROGRAM)`. Closing it is “Not now”.
pub fn program_dialog(ui: &mut Ui<'_>, waiting: &Waiting) -> Option<ProgramOffer> {
    let (Some(offer), Some(title)) = (&waiting.offer, waiting.asked_for()) else { return None };
    if !ui.is_dialog_open(PROGRAM) {
        return Some(ProgramOffer::NotNow);
    }
    let name = offer.title();
    let failed = !waiting.problem.is_empty();
    let mut event = None;
    ui.dialog(PROGRAM).title(format!("Install {name}?")).children(|ui| {
        take_keys();
        ui.text(format_args!("“{title}” needs {name}, and goes on by itself when it is installed.")).w_fill();
        if !offer.brings.is_empty() {
            ui.text(format_args!("It brings {}, which it needs.", offer.brings)).muted().w_fill();
        }
        if failed {
            problem(ui, &waiting.problem);
            ui.text("Or install it in a terminal, and try again:").w_fill();
            event = steps(ui, &offer.steps).map(ProgramOffer::Copy);
        }
        ui.row().w_fill().gap(space::SMALL).justify_end().children(|ui| {
            if ui.button("Not now").outline().clicked() {
                event = Some(ProgramOffer::NotNow);
            }
            let install = if failed { "Try again".to_owned() } else { format!("Install {name}") };
            if ui.button(install).primary().clicked() {
                event = Some(ProgramOffer::Install);
            }
        });
    });
    event
}
