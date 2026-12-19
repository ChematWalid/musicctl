//! The track that plays, large.

use cpui::Ui;

use super::cover::{cover, cover_with};
use crate::state::client::Playback;
use crate::state::covers::Art;
use crate::state::library::Track;
use crate::theme::{DISPLAY, size, space, text};

pub struct TrackStage<'a> {
    pub now: &'a Playback,
    pub art: &'a Art,
    /// Width and height of the cover.
    pub side: f32,
    /// What plays after it, if that is known, with its cover.
    pub next: Option<(&'a Track, &'a Art)>,
}

impl TrackStage<'_> {
    pub fn show(&self, ui: &mut Ui<'_>) {
        let now = self.now;
        let title = now.title.as_deref().unwrap_or("Unknown track");
        let of = now.album.as_deref().unwrap_or(title);
        let small = self.side < 300.0;
        ui.column().w(self.side).gap(space::LARGE).children(|ui| {
            let shadow = ui.theme().shadow;
            let around = ui.column().size(self.side, self.side);
            around.rounded(crate::theme::cover_radius(self.side)).shadow(32, 10, shadow).children(|ui| {
                let file = now.file.as_deref().unwrap_or(title);
                cover_with(ui, self.art, file, self.side, &format!("Cover of {of}"), |_| {});
            });
            ui.column().w_fill().gap(space::HAIR).children(|ui| {
                let size = if small { text::DISPLAY_SMALL } else { text::DISPLAY };
                let name = ui.text(title).font(DISPLAY).font_bold().text_size(size).line_height(size * 1.1);
                name.letter_spacing(-0.3).line_clamp(if small { 1 } else { 2 }).w_fill();
                ui.text(now.artist.as_deref().unwrap_or_default()).font_medium().truncate().w_fill();
                if let Some(album) = now.album.as_deref().filter(|album| !album.is_empty() && !small) {
                    ui.text(album).muted().truncate().w_fill();
                }
            });
        });
    }

    /// What comes next, for a line below.
    pub fn show_next(&self, ui: &mut Ui<'_>) {
        let Some((track, art)) = self.next else { return };
        ui.row().w(self.side).gap(space::MEDIUM).items_center().children(|ui| {
            cover(ui, art, &track.file, size::COVER_ROW);
            ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
                ui.text("Next").muted().text_sm();
                ui.text(format_args!("{}, {}", track.title, track.artist)).truncate();
            });
        });
    }
}
