//! What plays now, and the commands to the player.

use std::time::Duration;

use cpui::Ui;

use super::client::{Client, Playback, State};
use super::library::Track;
use super::shared::Shared;
use crate::args;

#[derive(Default)]
pub struct Player {
    pub now: Playback,
    /// When `now` was true.
    at: Duration,
}

impl Player {
    pub fn update(&mut self, ui: &Ui<'_>, now: Playback) {
        (self.now, self.at) = (now, ui.elapsed());
    }

    /// The file that is in the player, and whether it plays now.
    pub fn current(&self) -> Option<(&str, bool)> {
        let file = self.now.file.as_deref().filter(|_| self.now.player.is_some())?;
        Some((file, self.now.state == State::Playing))
    }

    /// Seconds into the track. The player reports only jumps, so the rest is counted here.
    pub fn position(&self, ui: &Ui<'_>) -> Option<f64> {
        let passed = match self.now.state {
            State::Playing => ui.elapsed().saturating_sub(self.at).as_secs_f64(),
            _ => 0.0,
        };
        let position = self.now.position? + passed;
        Some(position.min(self.now.duration.unwrap_or(f64::INFINITY)))
    }

    pub fn toggle(&self, ui: &Ui<'_>, shared: &mut Shared) {
        if self.now.player.is_some() {
            shared.control(ui, args!["toggle"]);
        }
    }

    /// Goes to `seconds`, and shows that at once.
    pub fn seek(&mut self, ui: &Ui<'_>, shared: &mut Shared, seconds: f64) {
        (self.now.position, self.at) = (Some(seconds), ui.elapsed());
        shared.control(ui, args!["seek", format!("{seconds:.0}")]);
    }

    pub fn set_volume(&mut self, ui: &Ui<'_>, shared: &mut Shared, volume: f64) {
        self.now.volume = Some(volume);
        shared.control(ui, args!["volume", format!("{volume:.0}")]);
    }
}

impl Shared {
    /// Plays music in the background until it ends or the window closes.
    pub fn play(&mut self, ui: &Ui<'_>, args: Vec<String>) {
        self.play_with(ui, |_| args);
    }

    /// [Plays](Self::play) with the command line that `args` finds.
    pub fn play_with(&mut self, ui: &Ui<'_>, args: impl FnOnce(&dyn Client) -> Vec<String> + Send + 'static) {
        self.queue.clear();
        self.call(
            ui,
            move |client| {
                let envelope = client.command(&args(client))?;
                if let Some(player) = envelope.started_player() {
                    client.own_player(player);
                }
                if envelope.ok { Ok(envelope.meta.warnings) } else { Err(envelope.message()) }
            },
            |gui, ui, result| match result {
                Ok(warnings) => {
                    for warning in warnings {
                        ui.toast(warning).warning();
                    }
                    gui.shared.control(ui, args!["status"]);
                }
                Err(error) => {
                    gui.shared.queue.clear();
                    gui.shared.error = Some(error);
                }
            },
        );
    }

    /// What plays after `file`, if that is known.
    pub fn after(&self, file: &str) -> Option<&Track> {
        let mut places = (0..self.queue.len()).filter(|&i| self.queue[i].file == file);
        // Where the same track is there twice, which of them plays is not known.
        let place = places.next().filter(|_| places.next().is_none())?;
        self.queue.get(place + 1)
    }

    /// See [`Client::own_player`](super::client::Client::own_player).
    pub fn own_player(&self, player: &str) {
        self.client.own_player(player);
    }

    /// `musicctl player ACTION`.
    pub fn control(&mut self, ui: &Ui<'_>, action: Vec<String>) {
        let args = [args!["player"], action].concat();
        self.call(
            ui,
            move |client| client.command(&args)?.data(),
            |gui, ui, result| match result {
                Ok(playback) => gui.player.update(ui, playback),
                Err(error) => {
                    ui.toast(error).danger().key("player");
                }
            },
        );
    }
}
