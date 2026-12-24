//! Questions in front of the window. A dialog is open after `ui.open_dialog(id)`.

use cpui::Ui;

use crate::components::own_keys::take_keys;
use crate::theme::space;

/// Asks before something is destroyed or replaced; returns whether the user agreed.
pub fn confirm(ui: &mut Ui<'_>, id: &str, title: &str, text: &str, confirm: &str) -> bool {
    if ui.is_dialog_open(id) {
        take_keys();
    }
    ui.alert_dialog(id, title).description(text).confirm(confirm).danger().confirmed()
}

/// Asks for a line of text; returns whether `value` is the answer.
pub fn prompt(
    ui: &mut Ui<'_>,
    id: &str,
    title: &str,
    label: &str,
    value: &mut String,
    confirm: &str,
) -> bool {
    let mut answered = false;
    ui.dialog(id).title(title).children(|ui| {
        take_keys();
        let typed = ui
            .field(label)
            .children(|ui| ui.text_input(value).aria_label(label).autofocus().w_fill().submitted());
        let ready = !value.trim().is_empty();
        answered = dialog_buttons(ui, id, confirm, ready) || (typed && ready);
    });
    if answered {
        ui.close_dialog(id);
    }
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
