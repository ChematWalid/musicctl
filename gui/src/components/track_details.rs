//! Tags and lyrics of one track.

use cpui::Ui;

use super::cover::cover_with;
use super::link_text::{album_words, artist_words, link_paragraph};
use crate::state::covers::Art;
use crate::state::library::{Details, Source};
use crate::theme::{DISPLAY, space};

/// `art` is its cover, `side` wide. Returns the page of the name that was clicked.
pub fn track_details(ui: &mut Ui<'_>, track: &Details, art: &Art, side: f32) -> Option<Source> {
    let mut opened = None;
    let of = if track.album.is_empty() { &track.title } else { &track.album };
    cover_with(ui, art, &track.file, side, &format!("Cover of {of}"), |_| {});
    ui.column().w_fill().gap(space::HAIR).children(|ui| {
        ui.title(&track.title).font(DISPLAY).w_fill().selectable();
        opened = link_paragraph(ui, &artist_words(&track.artist, &track.artists));
    });
    ui.description_list().children(|list| {
        let album = album_words(&track.album, &track.album_artist);
        list.item("Album").children(|ui| opened = link_paragraph(ui, &album).or(opened.take()));
        let year = if track.year == 0 { String::new() } else { track.year.to_string() };
        for (label, value) in [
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
    opened
}
