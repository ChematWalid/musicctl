//! What Home shows at the end of a year: the way to its review.

use cpui::{IconName, Ui};

use crate::theme::{DISPLAY, space, text};

/// Returns whether to open the review of `year`.
pub fn year_card(ui: &mut Ui<'_>, year: i32) -> bool {
    let t = ui.theme();
    let card =
        ui.row().w_fill().p(space::LARGE).gap(space::LARGE).items_center().rounded(t.radius).bg(t.muted);
    card.children(|ui| {
        ui.column().w_fill().gap(space::TIGHT).children(|ui| {
            ui.text(format_args!("Your {year} in music")).font(DISPLAY).font_bold().text_size(text::SUBTITLE);
            ui.text("The songs, artists and days that made it.").muted().w_fill();
        });
        ui.button("Look back").icon(IconName::Sparkle).primary().large().clicked()
    })
}
