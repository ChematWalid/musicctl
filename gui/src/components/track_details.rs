//! Tags and lyrics of one track.

use cpui::Ui;

use crate::state::library::Details;
use crate::theme::space;

pub fn track_details(ui: &mut Ui<'_>, track: &Details) {
    ui.title(&track.title).w_fill().selectable();
    ui.text(&track.artist).muted().w_fill().selectable();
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
