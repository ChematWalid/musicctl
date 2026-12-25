//! What a screen shows instead of nothing.

use cpui::{IconName, Ui};

use crate::theme::{size, space};

/// `about` says what would be here, or what to do; it may be empty.
pub fn empty(ui: &mut Ui<'_>, icon: IconName, title: &str, about: &str) {
    let empty = ui.empty(title).icon(icon);
    if !about.is_empty() {
        empty.description(about);
    }
}

/// The same as a block at the top, with what to do about it directly below.
pub fn empty_with(
    ui: &mut Ui<'_>,
    icon: IconName,
    title: &str,
    about: &str,
    content: impl FnOnce(&mut Ui<'_>),
) {
    ui.column().w_fill().pt(space::LARGE).gap(space::SMALL).items_center().children(|ui| {
        let muted = ui.theme().muted_foreground;
        ui.icon(icon).size(size::COVER_SMALL).text_color(muted);
        ui.heading(title);
        if !about.is_empty() {
            ui.text(about).muted();
        }
        ui.column().w_fill().children(content);
    });
}
