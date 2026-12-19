//! Tags and lyrics of one track.

use cpui::Ui;

use super::cover::cover_with;
use crate::state::covers::Art;
use crate::state::library::Details;
use crate::theme::{DISPLAY, space};

/// `art` is its cover, `side` wide.
pub fn track_details(ui: &mut Ui<'_>, track: &Details, art: &Art, side: f32) {
    let of = if track.album.is_empty() { &track.title } else { &track.album };
    cover_with(ui, art, &track.file, side, &format!("Cover of {of}"), |_| {});
    ui.column().w_fill().gap(space::HAIR).children(|ui| {
        ui.title(&track.title).font(DISPLAY).w_fill().selectable();
        ui.text(&track.artist).muted().w_fill().selectable();
    });
    ui.description_list().children(|list| {
        let year = if track.year == 0 { String::new() } else { track.year.to_string() };
        for (label, value) in [
            ("Album", &track.album),
            ("Genre", &track.genre),
            ("Year", &year),
            ("Length", &track.length),
            ("Plays", &track.plays.to_string()),
            ("Playlists", &track.playlists.join(", ")),
            ("File", &track.file),
        ] {
            if !value.is_empty() {
                list.item(label).text(value);
            }
        }
    });
    ui.separator();
    if track.lyrics.is_empty() {
        ui.text("No lyrics").muted();
    }
    // One text per line: each is aligned by its own direction.
    ui.column().w_fill().gap(space::TIGHT).children(|ui| {
        for line in track.lyrics.lines() {
            ui.text(line).w_fill().selectable();
        }
    });
}
