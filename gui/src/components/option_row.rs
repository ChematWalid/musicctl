//! One of several things that can be started or switched on.

use cpui::Ui;

use crate::theme::space;

/// A name with what it is, and `controls` at the end of the row.
pub fn option_row(ui: &mut Ui<'_>, name: &str, about: &str, controls: impl FnOnce(&mut Ui<'_>)) {
    let row = ui.row().w_fill().p(space::MEDIUM).gap(space::MEDIUM).items_center().bordered().rounded_md();
    row.children(|ui| {
        ui.column().w_fill().gap(space::HAIR).children(|ui| {
            ui.text(name).font_medium();
            ui.text(about).muted().text_sm().w_fill();
        });
        controls(ui);
    });
}
