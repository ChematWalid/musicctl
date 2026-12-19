//! The track that plays: its cover, what comes next, and its lyrics in time with it.

use std::time::Duration;

use cpui::{Color, Gradient, IconName, Ui};

use crate::args;
use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::components::lyrics::Lyrics;
use crate::components::track_stage::TrackStage;
use crate::state::client::{Client, State};
use crate::state::covers::Art;
use crate::state::library::{self, Details};
use crate::state::loaded::Loaded;
use crate::state::player::Player;
use crate::state::shared::Shared;
use crate::theme::{self, Stage, Tint, size, space, text};

#[derive(Default)]
pub struct Playing {
    details: Loaded<Details>,
    /// File whose lyrics are loaded.
    file: Option<String>,
    lyrics: Lyrics,
}

impl Playing {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, player: &Player, tint: Tint) {
        let now = &player.now;
        if self.file != now.file {
            self.file.clone_from(&now.file);
            self.lyrics = Lyrics::default();
            self.details.clear();
            if let Some(file) = now.file.clone() {
                let show = move |client: &dyn Client| library::show(client, &file);
                shared.load(ui, &mut self.details, |gui| &mut gui.playing.details, show);
            }
        }
        if now.player.is_none() {
            let hint = "Play something from the library. Its cover and lyrics appear here.";
            empty(ui, IconName::Music, "Nothing is playing", hint);
            return;
        }
        let colours = theme::stage(ui.theme(), tint);
        ui.with_theme(colours.theme, |ui| {
            let ink = ui.theme().foreground;
            let [top, bottom] = colours.colours;
            let stage = ui.column().fill().bg_gradient(Gradient::linear(180.0, top, bottom)).text_color(ink);
            stage.children(|ui| self.stage(ui, shared, player, &colours));
        });
    }

    fn stage(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, player: &Player, colours: &Stage) {
        let now = &player.now;
        let (width, height) = ui.window_size();
        let (width, height) = (width - size::SIDEBAR, height - size::PLAYER_BAR);
        let next = now.file.as_deref().and_then(|file| shared.after(file)).cloned();
        // Below the cover: the names, and what comes next.
        let (names, after) = (if height < size::ROOMY_FROM { 88.0 } else { 150.0 }, 64.0);
        let room = height - 2.0 * space::WIDE - names - if next.is_some() { after } else { 0.0 };
        let wordless = now.file.is_none()
            || self.details.value.as_ref().is_some_and(|t| t.timed.is_empty() && t.lyrics.is_empty());
        // In a low window, what would be below the cover is beside it when no lyrics are there.
        let beside = wordless && height < size::ROOMY_FROM;
        let room = if beside { height - 2.0 * space::WIDE } else { room };
        // In steps: each size is read from the file again.
        let side = (room.min(width * 0.4).min(size::COVER_STAGE) / 20.0).floor().max(6.0) * 20.0;
        let art = match &now.file {
            Some(file) => shared.covers.track(ui, file, side),
            None => Art::None,
        };
        let next_art = next.as_ref().map(|next| shared.covers.track(ui, &next.file, size::COVER_ROW));
        let names = if beside { width - side - 3.0 * space::WIDE } else { side };
        let after = next.as_ref().zip(next_art.as_ref());
        let stage = TrackStage { now, art: &art, side, width: names.min(size::COVER_STAGE), after };
        let lines = if beside || side >= 300.0 { 2 } else { 1 };
        if wordless {
            let why = match now.file {
                Some(_) => "No lyrics. Maintenance → Lyrics can look for them.",
                None => "This track is not in your library, so its lyrics are not known.",
            };
            let around = if beside { ui.row() } else { ui.column() };
            let gap = if beside { space::WIDE } else { space::LARGE };
            around.fill().center().gap(gap).children(|ui| {
                stage.cover(ui);
                ui.column().gap(space::LARGE).children(|ui| {
                    stage.names(ui, lines);
                    stage.next(ui);
                    ui.text(why).muted().text_sm();
                });
            });
            return;
        }
        ui.row().fill().px(space::WIDE).gap(space::WIDE).children(|ui| {
            ui.column().h_fill().py(space::WIDE).justify_center().gap(space::LARGE).children(|ui| {
                stage.cover(ui);
                stage.names(ui, lines);
                stage.next(ui);
            });
            let size = if width - side < 560.0 { text::LYRIC_NARROW } else { text::LYRIC };
            ui.column().fill().children(|ui| self.words(ui, shared, player, (size, colours)));
        });
    }

    /// The lyrics, as far as they are read.
    fn words(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        player: &Player,
        (size, colours): (f32, &Stage),
    ) {
        let now = &player.now;
        let Some(track) = &self.details.value else {
            ui.column().fill().justify_center().children(|ui| loaded(ui, &self.details, |_, _| {}));
            return;
        };
        if track.timed.is_empty() {
            ui.key(&track.file, |ui| {
                ui.scroll().fill().py(space::WIDE).gap(size * 0.4).children(|ui| {
                    ui.text("These lyrics have no times, so they do not follow the music.").muted().text_sm();
                    for line in track.lyrics.lines() {
                        ui.text(line).w_fill().text_size(size).line_height(size * 1.25).selectable();
                    }
                });
            });
            return;
        }
        let playing = now.state == State::Playing;
        let position = player.position(ui);
        let seek = ui.stack().fill().children(|ui| {
            let seek = ui.key(&track.file, |ui| {
                let look = (size, colours.unsung);
                self.lyrics.show(ui, &track.timed, position, playing, look)
            });
            fade(ui, colours.colours);
            if self.lyrics.is_away() {
                ui.row().absolute().bottom(space::PAGE).right(0).children(|ui| {
                    if ui.button("Follow the song").icon(IconName::Mic).primary().clicked() {
                        self.lyrics.follow();
                    }
                });
            }
            seek
        });
        if let Some(start) = seek.filter(|_| now.can_seek != Some(false)) {
            shared.control(ui, args!["seek", format!("{start:.2}")]);
        }
        if playing {
            ui.request_repaint_after(Duration::from_millis(60));
        }
    }
}

/// Lets the lines at the top and the bottom fade into the background, which is `colours` there.
fn fade(ui: &mut Ui<'_>, [top, bottom]: [Color; 2]) {
    let down = Gradient::linear(180.0, top, top.alpha(0.0));
    ui.column().absolute().top(0).left(0).right(0).h(space::WIDE).bg_gradient(down).children(|_| {});
    let up = Gradient::linear(0.0, bottom, bottom.alpha(0.0));
    ui.column().absolute().bottom(0).left(0).right(0).h(space::WIDE).bg_gradient(up).children(|_| {});
}

#[cfg(test)]
impl Playing {
    /// Whether the lyrics of the track that plays are there.
    pub fn is_ready(&self) -> bool {
        self.details.value.is_some()
    }
}
