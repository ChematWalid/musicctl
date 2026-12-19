//! The top of a screen.

use cpui::Ui;

use crate::theme::space;

/// A screen's title, with what it is for.
pub fn header(ui: &mut Ui<'_>, title: &str, about: &str) {
    ui.column().w_fill().gap(space::TIGHT).children(|ui| {
        ui.title(title);
        ui.text(about).muted().w_fill();
    });
}
