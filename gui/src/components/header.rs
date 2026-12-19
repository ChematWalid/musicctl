//! The top of a screen.

use cpui::Ui;

use crate::theme::{DISPLAY, space};

/// A screen's title, with what it is for (may be empty).
pub fn header(ui: &mut Ui<'_>, title: &str, about: &str) {
    ui.column().w_fill().gap(space::TIGHT).children(|ui| {
        ui.title(title).font(DISPLAY).font_bold();
        if !about.is_empty() {
            ui.text(about).muted().w_fill();
        }
    });
}
