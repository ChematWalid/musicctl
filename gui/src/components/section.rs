//! A titled part of a screen.

use cpui::Ui;

/// A card with a title, what it is for (may be empty), and `body` below.
pub fn section(ui: &mut Ui<'_>, title: &str, about: &str, body: impl FnOnce(&mut Ui<'_>)) {
    ui.card().w_fill().children(|ui| {
        ui.heading(title);
        if !about.is_empty() {
            ui.text(about).muted().w_fill();
        }
        body(ui);
    });
}
