//! Tags and lyrics of one track.

use cpui::{Font, IconName, Response, Ui};

use super::cut_text::is_cut;
use super::like_button::{LikeButton, SongEvent};
use super::link_text::{album_words, artist_words, link_paragraph, playlist_words};
use super::lyrics_gap::{LyricsEvent, lyrics_gap};
use super::play_cover::{CoverUse, cover_button};
use crate::state::covers::Art;
use crate::state::library::{Details, Source};
use crate::state::lyrics::Step;
use crate::state::lyrics_form::EDIT;
use crate::theme::{DISPLAY, space};

/// What was used in the details of a song.
pub struct DetailsUsed {
    pub event: Option<SongEvent>,
    /// The cover, which is to play it.
    pub cover: Response,
    pub lyrics: Option<LyricsEvent>,
    /// To change its tags.
    pub edit: bool,
    pub edit_lyrics: bool,
}

/// `art` is its cover, `side` wide. `step` is how far the search for its lyrics is.
///
/// There is one text per line: each is aligned by its own direction.
pub fn track_details(
    ui: &mut Ui<'_>,
    track: &Details,
    (liked, step): (bool, Option<Step>),
    art: &Art,
    side: f32,
) -> DetailsUsed {
    let (mut opened, mut used) = (None, false);
    let label = format!("Play {}", track.title);
    let cover = cover_button(ui, (art, &track.file, side), CoverUse::Play, &label, true);
    ui.column().w_fill().gap(space::HAIR).children(|ui| {
        ui.row().w_fill().gap(space::SMALL).items_start().children(|ui| {
            ui.row().w_fill().overflow_hidden().children(|ui| title(ui, &track.title));
            used = LikeButton { liked, adds: false, key: None, tab_stop: true, of: "" }.show(ui);
        });
        opened = link_paragraph(ui, &artist_words(&track.artist, &track.artists));
    });
    let opened = tags(ui, track).or(opened);
    let edit = ui.button("Edit tags…").icon(IconName::Edit).outline().small().clicked();
    ui.separator();
    let lyrics = if track.lyrics.is_empty() {
        lyrics_gap(ui, track.without_lyrics(), step)
    } else {
        ui.text(&track.lyrics_from).muted().text_sm().w_fill();
        None
    };
    let edit_lyrics = ui.button(EDIT).icon(IconName::Edit).outline().small().clicked();
    ui.column().w_fill().gap(space::TIGHT).children(|ui| {
        for line in track.lyrics.lines() {
            ui.text(line).w_fill().selectable();
        }
    });
    let event = used.then_some(SongEvent::Like(!liked)).or(opened.map(SongEvent::Open));
    DetailsUsed { event, cover, lyrics, edit, edit_lyrics }
}

/// Smaller where its longest word has no room.
fn title(ui: &mut Ui<'_>, title: &str) {
    let word = title.split_whitespace().max_by_key(|word| word.chars().count()).unwrap_or_default();
    let large = Font::ui(ui.theme().font_size_title).bold();
    let title = if is_cut(ui, word, large) { ui.heading(title) } else { ui.title(title) };
    title.font(DISPLAY).w_fill().selectable();
}

/// What the tags say, and where the song is. Returns the album or playlist that was clicked.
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
        ] {
            if !value.is_empty() {
                list.item(label).text(value);
            }
        }
        if !track.playlists.is_empty() {
            let playlists = playlist_words(&track.playlists);
            list.item("Playlists").children(|ui| opened = link_paragraph(ui, &playlists).or(opened.take()));
        }
        if !track.file.is_empty() {
            list.item("File").text(&track.file);
        }
    });
    opened
}
