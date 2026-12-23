//! A line above a list that says why it looks as it does, with a button to change that.

use cpui::Ui;

use crate::theme::space;

/// Returns whether the `button` was clicked; `label` is its name where the line is not seen.
pub fn notice_line(ui: &mut Ui<'_>, text: &str, button: &str, label: &str) -> bool {
    ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
        ui.text(text).tabular_nums(true).truncate();
        ui.button(button).outline().aria_label(label).clicked()
    })
}
