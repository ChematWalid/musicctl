//! Questions in front of the window. A dialog is open after `ui.open_dialog(id)`.

use cpui::Ui;

use super::problem::problem;
use crate::components::own_keys::take_keys;
use crate::state::questions::{PROMPT, Prompt};
use crate::theme::space;

/// Asks before something is destroyed or replaced; returns whether the user agreed.
pub fn confirm(ui: &mut Ui<'_>, id: &str, title: &str, text: &str, confirm: &str) -> bool {
    if ui.is_dialog_open(id) {
        take_keys();
    }
    ui.alert_dialog(id, title).description(text).confirm(confirm).danger().confirmed()
}

/// Asks for a line of text; returns whether it is to be used. It stays open until that is done.
pub fn prompt(ui: &mut Ui<'_>, asked: &mut Prompt, (busy, refused): (bool, Option<&str>)) -> bool {
    let mut answered = false;
    ui.dialog(PROMPT).title(&asked.title).children(|ui| {
        take_keys();
        let typed = ui.field(&asked.label).children(|ui| {
            let input = ui.text_input(&mut asked.value).aria_label(&asked.label);
            input.autofocus().w_fill().submitted()
        });
        if let Some(why) = refused {
            problem(ui, why);
        }
        let ready = !asked.value.trim().is_empty() && !busy;
        answered = staying_buttons(ui, PROMPT, &asked.confirm, ready) || (typed && ready);
    });
    answered
}

/// The buttons of the dialog `id`. Closes it when it returns true.
pub fn dialog_buttons(ui: &mut Ui<'_>, id: &str, confirm: &str, ready: bool) -> bool {
    let confirmed = staying_buttons(ui, id, confirm, ready);
    if confirmed {
        ui.close_dialog(id);
    }
    confirmed
}

/// The same for a dialog that stays open until what it asks for is done.
pub fn staying_buttons(ui: &mut Ui<'_>, id: &str, confirm: &str, ready: bool) -> bool {
    let mut confirmed = false;
    ui.row().w_fill().gap(space::SMALL).justify_end().children(|ui| {
        if ui.button("Cancel").outline().clicked() {
            ui.close_dialog(id);
        }
        confirmed = ui.button(confirm).primary().disabled(!ready).clicked();
    });
    confirmed
}
