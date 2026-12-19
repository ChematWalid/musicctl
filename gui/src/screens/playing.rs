//! The lyrics of the track that plays, in time with it.

use std::time::Duration;

use cpui::{Align, IconName, Ui};

use crate::args;
use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::components::lyrics::Lyrics;
use crate::state::client::{Client, State};
use crate::state::library::{self, Details};
use crate::state::loaded::Loaded;
use crate::state::player::Player;
use crate::state::shared::Shared;
use crate::theme::space;

#[derive(Default)]
pub struct Playing {
    details: Loaded<Details>,
    /// File whose lyrics are loaded.
    file: Option<String>,
    lyrics: Lyrics,
}

impl Playing {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, player: &Player) {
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
            let hint = "Play something from the library: its lyrics appear here as it goes.";
            empty(ui, IconName::Music, "Nothing is playing", hint);
            return;
        }
        ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
            ui.column().w_fill().gap(space::TIGHT).children(|ui| {
                ui.title(now.title.as_deref().unwrap_or("Unknown track")).truncate();
                ui.text(now.artist.as_deref().unwrap_or_default()).muted().truncate();
            });
            if self.lyrics.is_away() && ui.button("Follow the song").icon(IconName::Mic).outline().clicked() {
                self.lyrics.follow();
            }
        });
        if now.file.is_none() {
            empty(ui, IconName::Mic, "No lyrics", "This track is not in your library.");
            return;
        }
        let Some(track) = &self.details.value else {
            loaded(ui, &self.details, |_, _| {});
            return;
        };
        if track.timed.is_empty() {
            let without = "Maintenance → Lyrics can look for them.";
            if track.lyrics.is_empty() {
                empty(ui, IconName::Mic, "No lyrics", without);
                return;
            }
            ui.text("These lyrics have no times, so they do not follow the music.").muted().text_sm();
            ui.key(&track.file, |ui| {
                ui.scroll().fill().gap(space::SMALL).children(|ui| {
                    for line in track.lyrics.lines() {
                        ui.text(line).w_fill().text_align(Align::Center).selectable();
                    }
                });
            });
            return;
        }
        let playing = now.state == State::Playing;
        let position = player.position(ui);
        let seek = ui.key(&track.file, |ui| self.lyrics.show(ui, &track.timed, position, playing));
        if let Some(start) = seek.filter(|_| now.can_seek != Some(false)) {
            shared.control(ui, args!["seek", format!("{start:.2}")]);
        }
        if playing {
            ui.request_repaint_after(Duration::from_millis(60));
        }
    }
}

#[cfg(test)]
impl Playing {
    /// Whether the lyrics of the track that plays are there.
    pub fn is_ready(&self) -> bool {
        self.details.value.is_some()
    }
}
