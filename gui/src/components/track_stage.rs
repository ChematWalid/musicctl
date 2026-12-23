//! The track that plays, large.

use cpui::{FontWeight, Ui};

use super::cover::{cover, cover_with};
use super::like_button::{LikeButton, SongEvent};
use super::link_text::{Look, Words, album_words, link_text, playing_artists};
use crate::state::client::Playback;
use crate::state::covers::Art;
use crate::state::library::Source;
use crate::state::queue::QueueTrack;
use crate::theme::{self, DISPLAY, size, space, text};

const UNKNOWN: &str = "Unknown song";

pub struct TrackStage<'a> {
    pub now: &'a Playback,
    pub art: &'a Art,
    /// Width and height of the cover.
    pub side: f32,
    /// That of the names.
    pub width: f32,
    pub liked: bool,
    /// What plays after it, if that is known, with its cover.
    pub after: Option<(&'a QueueTrack, &'a Art)>,
}

impl TrackStage<'_> {
    pub fn cover(&self, ui: &mut Ui<'_>) {
        let (now, side) = (self.now, self.side);
        let title = now.title.as_deref().unwrap_or(UNKNOWN);
        let of = now.album.as_deref().unwrap_or(title);
        let shadow = ui.theme().shadow;
        let around = ui.column().size(side, side).rounded(theme::cover_radius(side));
        around.shadow(32, 10, shadow).children(|ui| {
            let name = now.cover_name().unwrap_or(title);
            cover_with(ui, self.art, name, side, &format!("Cover of {of}"), |_| {});
        });
    }

    /// Title, artist and, where there is room, album. A title in `lines` lines at most. Returns
    /// what was clicked.
    pub fn names(&self, ui: &mut Ui<'_>, lines: u32) -> Option<SongEvent> {
        ui.row().w(self.width).gap(space::SMALL).items_center().children(|ui| {
            let opened = self.words(ui, lines).map(SongEvent::Open);
            let used = self.now.can_be_liked() && LikeButton::playing(self.liked, self.now.preview).show(ui);
            opened.or(used.then_some(SongEvent::Like(!self.liked)))
        })
    }

    fn words(&self, ui: &mut Ui<'_>, lines: u32) -> Option<Source> {
        let now = self.now;
        let small = self.side < 300.0;
        ui.column().w_fill().gap(space::HAIR).children(|ui| {
            let size = if small { text::DISPLAY_SMALL } else { text::DISPLAY };
            let name = ui.text(now.title.as_deref().unwrap_or(UNKNOWN)).font(DISPLAY).font_bold();
            let name = name.text_size(size).line_height(size * 1.1).letter_spacing(-0.3);
            name.line_clamp(lines).w_fill();
            let color = ui.theme().foreground;
            let look = Look { color, weight: FontWeight::MEDIUM, ..Look::quiet(ui) };
            let (artist, _) = link_text(ui, &playing_artists(now), look);
            let album = now.album.as_deref().filter(|album| !album.is_empty() && lines > 1);
            let album = album.and_then(|album| {
                let words = match &now.album_artist {
                    _ if now.file.is_none() => vec![Words::plain(album)],
                    artist => album_words(album, artist.as_deref().unwrap_or_default()),
                };
                let look = Look::quiet(ui);
                ui.key("album", |ui| link_text(ui, &words, look).0)
            });
            artist.or(album)
        })
    }

    /// What comes next, for a line below.
    pub fn next(&self, ui: &mut Ui<'_>) {
        let Some((track, art)) = self.after else { return };
        ui.row().w(self.width).gap(space::MEDIUM).items_center().children(|ui| {
            cover(ui, art, track.file.as_deref().unwrap_or(&track.label), size::COVER_ROW);
            ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
                ui.text("Next").muted().text_sm();
                let artist = if track.artist.is_empty() { "" } else { ", " };
                ui.text(format_args!("{}{artist}{}", track.title, track.artist)).truncate();
            });
        });
    }
}
