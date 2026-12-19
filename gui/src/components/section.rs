//! A titled part of a screen.

use cpui::Ui;

use crate::theme::space;

/// A title, what it is for (may be empty), and `body` below.
pub fn section(ui: &mut Ui<'_>, title: &str, about: &str, body: impl FnOnce(&mut Ui<'_>)) {
    ui.column().w_fill().pb(space::PAGE).gap(space::MEDIUM).children(|ui| {
        ui.heading(title);
        if !about.is_empty() {
            ui.text(about).muted().w_fill();
        }
        body(ui);
    });
}
