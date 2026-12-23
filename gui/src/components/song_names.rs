//! A song in a list: its title over its artists.

use cpui::{Font, FontWeight, Response, Ui};

use super::cut_text::cut_text;
use super::link_text::{Look, Words, link_text};
use crate::state::library::Source;
use crate::theme::space;

/// The title over the artists, who lead to their pages. Returns the page that was asked for, and the area of the
/// artists, which have this `look`.
pub fn title_and_artists(
    ui: &mut Ui<'_>,
    title: &str,
    artists: &[Words],
    look: Look,
    current: bool,
) -> (Option<Source>, Option<Response>) {
    ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
        title_line(ui, title, current);
        if artists.is_empty() {
            return (None, None);
        }
        let (open, area) = link_text(ui, artists, look);
        (open, Some(area))
    })
}

fn title_line(ui: &mut Ui<'_>, title: &str, current: bool) {
    let t = ui.theme();
    cut_text(ui, title, Font::ui(t.font_size).weight(FontWeight::MEDIUM), |text| {
        text.font_medium().when(current, |text| text.text_color(t.accent))
    });
}
