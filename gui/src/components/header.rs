//! The top of a screen.

use cpui::Ui;

use super::back_button::back_button;
use crate::theme::{DISPLAY, space};

/// A screen's title, with what it is for (may be empty), and the way `back` to the place of this name.
pub fn header(ui: &mut Ui<'_>, back: Option<&str>, title: &str, about: &str) {
    ui.column().w_fill().gap(space::TIGHT).children(|ui| {
        ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
            back_button(ui, back);
            ui.title(title).font(DISPLAY).font_bold();
        });
        if !about.is_empty() {
            ui.text(about).muted().w_fill();
        }
    });
}
