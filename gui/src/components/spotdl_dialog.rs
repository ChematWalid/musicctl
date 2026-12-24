//! The offer to install spotDL, for something that needs it.

use cpui::Ui;

use super::problem::problem;
use super::setup::programs::steps;
use crate::components::own_keys::take_keys;
use crate::state::spotdl::{SPOTDL, Spotdl};
use crate::theme::space;

pub enum SpotdlEvent {
    Install,
    NotNow,
    Copy(String),
}

/// Open after `ui.open_dialog(SPOTDL)`. Closing it is “Not now”.
pub fn spotdl_dialog(ui: &mut Ui<'_>, spotdl: &Spotdl) -> Option<SpotdlEvent> {
    let (Some(offer), Some(title)) = (&spotdl.offer, spotdl.asked_for()) else { return None };
    if !ui.is_dialog_open(SPOTDL) {
        return Some(SpotdlEvent::NotNow);
    }
    let failed = !spotdl.problem.is_empty();
    let mut event = None;
    ui.dialog(SPOTDL).title("Install spotDL?").children(|ui| {
        take_keys();
        ui.text(format_args!("“{title}” needs spotDL, and goes on by itself when it is installed.")).w_fill();
        if !offer.brings.is_empty() {
            ui.text(format_args!("It brings {}, which it needs.", offer.brings)).muted().w_fill();
        }
        if failed {
            problem(ui, &spotdl.problem);
            ui.text("Or install it in a terminal, and try again:").w_fill();
            event = steps(ui, &offer.steps).map(SpotdlEvent::Copy);
        }
        ui.row().w_fill().gap(space::SMALL).justify_end().children(|ui| {
            if ui.button("Not now").outline().clicked() {
                event = Some(SpotdlEvent::NotNow);
            }
            let install = if failed { "Try again" } else { "Install spotDL" };
            if ui.button(install).primary().autofocus().clicked() {
                event = Some(SpotdlEvent::Install);
            }
        });
    });
    event
}
