//! Tags and lyrics of one track.

use cpui::Ui;

use super::cover::cover_with;
use super::like_button::{LikeButton, SongEvent};
use super::link_text::{album_words, artist_words, link_paragraph};
use crate::state::covers::Art;
use crate::state::library::{Details, Source};
use crate::theme::{DISPLAY, space};

/// `art` is its cover, `side` wide. Returns what was clicked.
pub fn track_details(
    ui: &mut Ui<'_>,
    track: &Details,
    liked: bool,
    art: &Art,
    side: f32,
) -> Option<SongEvent> {
    let (mut opened, mut used) = (None, false);
    let of = if track.album.is_empty() { &track.title } else { &track.album };
    cover_with(ui, art, &track.file, side, &format!("Cover of {of}"), |_| {});
    ui.column().w_fill().gap(space::HAIR).children(|ui| {
        ui.row().w_fill().gap(space::SMALL).items_start().children(|ui| {
            ui.title(&track.title).font(DISPLAY).w_fill().selectable();
            used = LikeButton { liked, adds: false, key: None, tab_stop: true }.show(ui);
        });
        opened = link_paragraph(ui, &artist_words(&track.artist, &track.artists));
    });
    let opened = tags(ui, track).or(opened);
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
    used.then_some(SongEvent::Like(!liked)).or(opened.map(SongEvent::Open))
}

/// What the tags say, and where the song is. Returns the album if it was clicked.
fn tags(ui: &mut Ui<'_>, track: &Details) -> Option<Source> {
    let mut opened = None;
    ui.description_list().children(|list| {
        let album = album_words(&track.album, &track.album_artist);
        list.item("Album").children(|ui| opened = link_paragraph(ui, &album));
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
    opened
}
