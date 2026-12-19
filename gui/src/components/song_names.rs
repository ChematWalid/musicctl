//! A song in a list: its cover, and its title over its artist.

use cpui::Ui;

use super::cover::cover;
use crate::state::covers::Art;
use crate::theme::{size, space};

/// `of` names it for [`cover`].
pub fn song_names(ui: &mut Ui<'_>, art: &Art, of: &str, title: &str, artist: &str) {
    ui.row().fill().gap(space::MEDIUM).items_center().children(|ui| {
        cover(ui, art, of, size::COVER_ROW);
        title_and_artist(ui, title, artist, false);
    });
}

/// `current` marks the one in the player.
pub fn title_and_artist(ui: &mut Ui<'_>, title: &str, artist: &str, current: bool) {
    let accent = ui.theme().accent;
    // Not as wide as the row: right-to-left names would be far from their cover.
    ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
        let title = ui.text(title).font_medium().truncate();
        title.when(current, |title| title.text_color(accent));
        if !artist.is_empty() {
            ui.text(artist).muted().text_sm().truncate();
        }
    });
}
