//! The song that was selected last, beside the page.

use cpui::{Response, Ui};

use super::Tracks;
use crate::components::like_button::SongEvent;
use crate::components::loaded::loaded;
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
        let shelf = theme::shelf(&ui.theme());
        ui.column().w(width).h_fill().bg(shelf).children(|ui| {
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
                    Some(track) => {
                        let side = width - 2.0 * space::LARGE;
                        let art = shared.covers.track(ui, &track.file, side);
                        let liked = shared.likes.has(&track.file);
                        let (event, cover) = track_details(ui, track, liked, &art, side);
                        on_cover(ui, shared, track, &cover);
                        match event {
                            Some(SongEvent::Open(source)) => {
                                shared.later(ui, |model, ui| model.open(ui, source));
                            }
                            Some(SongEvent::Like(like)) => shared.like(ui, vec![track.file.clone()], like),
                            None => {}
                        }
                    }
                    None => loaded(ui, details, |_, _| {}),
                });
            });
        });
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
        menu.with_album(&track.album, &track.album_artist).menu()
    });
    if let Some(action) = menu.event {
        let label = format!("{} - {}", track.artist, track.title);
        let song = Named { file: track.file.clone(), label, title: track.title.clone() };
        shared.later(ui, |model, ui| model.on_songs(ui, &Picked::song(song), action));
    }
}

pub fn details_width(ui: &Ui<'_>) -> f32 {
    if ui.window_size().0 < size::DETAILS_FROM { size::DETAILS_NARROW } else { size::DETAILS }
}
