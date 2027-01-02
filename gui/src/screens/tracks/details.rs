//! The song that was selected last, beside the page.

use cpui::{Response, Ui};

use super::Tracks;
use crate::components::like_button::SongEvent;
use crate::components::loaded::loaded;
use crate::components::lyrics_gap::LyricsEvent;
use crate::components::menus::song::SongMenu;
use crate::components::menus::{Spot, menu_on};
use crate::components::track_details::track_details;
use crate::state::browse::Browse;
use crate::state::library::Details;
use crate::state::picked::{Named, Picked};
use crate::state::shared::Shared;
use crate::theme::{self, size, space};

impl Tracks {
    /// The details of that song, if they are open.
    pub fn details_pane(&self, ui: &mut Ui<'_>, shared: &mut Shared, browse: &Browse) {
        if !self.pane {
            return;
        }
        let width = details_width(ui);
        let top = if shared.opened.own_bar { size::WINDOW_BUTTON.1 } else { 0.0 };
        let shelf = theme::shelf(&shared.look, &ui.theme());
        ui.column().w(width).h_fill().pt(top).bg(shelf).children(|ui| {
            let details = &browse.details;
            if details.value.is_none() && details.error.is_none() {
                if browse.inspected.is_empty() {
                    ui.empty("Select a song").description("Its tags and lyrics appear here.");
                } else {
                    ui.empty("Loading…");
                }
                return;
            }
            ui.key(&browse.inspected, |ui| {
                let pane = ui.scroll().fill().p(space::LARGE).gap(space::MEDIUM);
                pane.children(|ui| match &details.value {
                    Some(track) => about(ui, shared, track, width - 2.0 * space::LARGE),
                    None => loaded(ui, details, |_, _| {}),
                });
            });
        });
    }
}

/// All about `track`, `side` wide.
fn about(ui: &mut Ui<'_>, shared: &mut Shared, track: &Details, side: f32) {
    let art = shared.covers.track(ui, &track.file, side);
    let liked = shared.likes.has(&track.file);
    shared.lyrics.note(track);
    let known = (liked, shared.lyrics.step(&track.file));
    let used = track_details(ui, track, known, &art, side);
    on_cover(ui, shared, track, &used.cover);
    if used.edit {
        shared.ask_for_tags(ui, Named::from(track));
    }
    if used.edit_lyrics {
        let song = Named::from(track);
        shared.later(ui, |model, ui| model.edit_lyrics(ui, song));
    }
    if let Some(event) = used.lyrics {
        on_lyrics(ui, shared, Named::from(track), event);
    }
    match used.event {
        Some(SongEvent::Open(source)) => {
            shared.later(ui, |model, ui| model.open(ui, source));
        }
        Some(SongEvent::Like(like)) => shared.like(ui, vec![track.file.clone()], like),
        None => {}
    }
}

/// The cover plays the song, and has its menu.
fn on_cover(ui: &mut Ui<'_>, shared: &mut Shared, track: &Details, cover: &Response) {
    if cover.clicked() {
        shared.play_song(ui, &track.file);
        return;
    }
    let liked = shared.likes.has(&track.file);
    let menu = menu_on(ui, Spot::of(cover), || {
        let menu = SongMenu::one(&track.artist, &track.artists, liked, shared.known_playlists());
        let menu = SongMenu { lyrics: shared.lyrics.wanted(&track.file), ..menu };
        menu.with_album(&track.album, &track.album_artist).menu()
    });
    if let Some(action) = menu.event {
        let song = Named::from(track);
        shared.later(ui, |model, ui| model.on_songs(ui, &Picked::song(song), action));
    }
}

/// Does what was asked where lyrics are missing.
pub fn on_lyrics(ui: &Ui<'_>, shared: &mut Shared, song: Named, event: LyricsEvent) {
    match event {
        LyricsEvent::Fetch => shared.fetch_lyrics(ui, &[song], true),
        LyricsEvent::Write => shared.write_lyrics(ui, song, false),
    }
}

pub fn details_width(ui: &Ui<'_>) -> f32 {
    if ui.window_size().0 < size::DETAILS_FROM { size::DETAILS_NARROW } else { size::DETAILS }
}
