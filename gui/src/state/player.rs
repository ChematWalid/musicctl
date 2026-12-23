//! What plays now, and the commands to the player.

use std::time::Duration;

use cpui::Ui;

use super::client::{Client, Playback, Repeat, Shuffle, SourceKind, State};
use super::library::Source;
use super::pipeline::{pick, pick_each};
use super::shared::Shared;
use crate::args;

#[derive(Default)]
pub struct Player {
    /// What the player says. Without one, the last song, where it stopped.
    pub now: Playback,
    /// When `now` was true.
    at: Duration,
    /// Counts the updates, to notice an answer that comes too late.
    updates: u64,
    /// The last song was asked to go on, which takes a moment.
    resuming: bool,
}

impl Player {
    /// The player says that `now` is true. When nothing plays, the last song is shown instead.
    pub fn update(&mut self, ui: &Ui<'_>, shared: &Shared, now: Playback) {
        self.updates += 1;
        if now.player.is_some() {
            self.set(ui, now);
            return;
        }
        let update = self.updates;
        shared.call(
            ui,
            |client| client.command(&args!["player", "last"])?.data::<Option<Playback>>(),
            move |model, ui, last| {
                if model.player.updates == update {
                    model.player.show_last(ui, last, now);
                }
            },
        );
    }

    /// Shows the last song, or without one the modes that `now` says.
    fn show_last(&mut self, ui: &Ui<'_>, last: Result<Option<Playback>, String>, now: Playback) {
        let last = last.unwrap_or_else(|error| {
            eprintln!("musicctl-gui: the last song is not known: {error}");
            None
        });
        self.set(ui, last.unwrap_or(now));
    }

    fn set(&mut self, ui: &Ui<'_>, now: Playback) {
        (self.now, self.at, self.resuming) = (now, ui.elapsed(), false);
    }

    /// The file that is in the player, and whether it plays now.
    pub fn current(&self) -> Option<(&str, bool)> {
        let file = self.now.file.as_deref().filter(|_| self.now.has_song())?;
        Some((file, self.now.state == State::Playing))
    }

    /// Whether `source` plays now (`Some(false)`: paused, or its last song waits); `None` if it is
    /// not what was chosen to play.
    pub fn plays(&self, source: &Source) -> Option<bool> {
        (self.source().as_ref() == Some(source)).then_some(self.now.state == State::Playing)
    }

    /// The list that was chosen to play, if the window can show it.
    pub fn source(&self) -> Option<Source> {
        let playing = self.now.source.as_ref().filter(|_| self.now.has_song())?;
        // Of this song: the player tells the names as somebody typed them, and an album without its artist.
        let spelled = |name: &str| name.to_lowercase() == playing.name.to_lowercase();
        match playing.kind {
            SourceKind::Library => Some(Source::Library),
            SourceKind::Playlist => Some(Source::Playlist(playing.name.clone())),
            SourceKind::Artist => {
                let name = self.now.artists.iter().find(|name| spelled(name)).unwrap_or(&playing.name);
                Some(Source::Artist(name.clone()))
            }
            // shortcut: unknown while a song of another album from the queue plays, until musicctl tells the
            // artist of the album that was chosen.
            SourceKind::Album => {
                let album = self.now.album.clone().filter(|name| spelled(name))?;
                Some(Source::Album { artist: self.now.album_artist.clone().unwrap_or_default(), album })
            }
            SourceKind::Search => Some(Source::Search(playing.name.clone())),
            _ => None,
        }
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

    /// Pauses or goes on, also with the last song after the player ended.
    pub fn toggle(&mut self, ui: &Ui<'_>, shared: &mut Shared) {
        if self.now.player.is_some() {
            shared.control(ui, args!["toggle"]);
        } else if self.now.has_song() && !self.resuming {
            self.resuming = true;
            shared.play(ui, args!["play", "--resume", "--background"]);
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

    pub fn mute(&mut self, ui: &Ui<'_>, shared: &mut Shared, muted: bool) {
        self.now.muted = Some(muted);
        shared.control(ui, args!["mute", if muted { "on" } else { "off" }]);
    }

    /// Also without a player: then the next list has the mode.
    pub fn set_shuffle(&mut self, ui: &Ui<'_>, shared: &mut Shared, mode: Shuffle) {
        self.now.shuffle = Some(mode);
        shared.control(ui, args!["shuffle", mode.word()]);
    }

    /// See [`set_shuffle`](Self::set_shuffle).
    pub fn set_repeat(&mut self, ui: &Ui<'_>, shared: &mut Shared, mode: Repeat) {
        self.now.repeat = Some(mode);
        shared.control(ui, args!["repeat", mode.word()]);
    }
}

impl Shared {
    /// Plays music in the background until it ends or the window closes.
    pub fn play(&mut self, ui: &Ui<'_>, args: Vec<String>) {
        self.play_with(ui, |_| args);
    }

    pub fn play_library(&mut self, ui: &Ui<'_>) {
        self.play(ui, args!["query", "--", "library | play --background"]);
    }

    /// Plays all of `source`.
    pub fn play_source(&mut self, ui: &Ui<'_>, source: &Source) {
        let songs = pick(source, &[]);
        self.play(ui, args!["query", "--", format!("{songs} | play --background")]);
    }

    /// Plays one song of the library.
    pub fn play_song(&mut self, ui: &Ui<'_>, file: &str) {
        let song = pick_each(&Source::Library, &[file.to_owned()]);
        self.play(ui, args!["query", "--", format!("{song} | play --background")]);
    }

    /// [Plays](Self::play) with the command line that `args` finds.
    pub fn play_with(&mut self, ui: &Ui<'_>, args: impl FnOnce(&dyn Client) -> Vec<String> + Send + 'static) {
        self.call(
            ui,
            move |client| {
                let envelope = client.command(&args(client))?;
                if let Some(player) = envelope.started_player() {
                    client.own_player(Some(player));
                }
                if envelope.ok { Ok(envelope.meta.warnings) } else { Err(envelope.message()) }
            },
            |model, ui, result| match result {
                Ok(warnings) => {
                    for warning in warnings {
                        ui.toast(warning).warning();
                    }
                    model.shared.control(ui, args!["status"]);
                }
                Err(error) => {
                    model.shared.error = Some(error);
                    // Whether the old music still plays is not known.
                    model.shared.control(ui, args!["status"]);
                }
            },
        );
    }

    /// See [`Client::own_player`](super::client::Client::own_player).
    pub fn own_player(&self, player: Option<&str>) {
        self.client.own_player(player);
    }

    /// See [`Client::owned_player`](super::client::Client::owned_player).
    pub fn owned_player(&self) -> Option<String> {
        self.client.owned_player()
    }

    /// See [`Client::own_preview`](super::client::Client::own_preview).
    pub fn own_preview(&self, player: Option<&str>) {
        self.client.own_preview(player);
    }

    /// `musicctl player ACTION`.
    pub fn control(&mut self, ui: &Ui<'_>, action: Vec<String>) {
        let asks = action == ["status"];
        let args = [args!["player"], action].concat();
        self.call(
            ui,
            move |client| client.command(&args)?.data(),
            move |model, ui, result: Result<Playback, String>| match result {
                Ok(playback) => model.playback(ui, playback),
                Err(error) => {
                    ui.toast(error).danger().key("player");
                    // What was shown at once is not true.
                    if !asks {
                        model.shared.control(ui, args!["status"]);
                    }
                }
            },
        );
    }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    fn player(now: serde_json::Value) -> Player {
        Player { now: serde_json::from_value(now).unwrap(), ..Player::default() }
    }

    #[test]
    fn only_what_was_chosen_plays() {
        let gym = Source::Playlist("Gym".into());
        let mut now = json!({"player": "mpv", "state": "playing", "title": "One",
                             "source": {"kind": "playlist", "name": "Gym"}});
        assert_eq!(player(now.clone()).plays(&gym), Some(true));
        assert_eq!(player(now.clone()).plays(&Source::Playlist("Same songs".into())), None);
        assert_eq!(player(now.clone()).plays(&Source::Library), None);
        now["state"] = "paused".into();
        assert_eq!(player(now.clone()).plays(&gym), Some(false));
        now["player"] = json!(null); // the last song waits
        assert_eq!(player(now.clone()).plays(&gym), Some(false));
        now["source"] = json!({"kind": "album", "name": "Gym"});
        assert_eq!(player(now.clone()).plays(&gym), None);
        now["source"] = json!({"kind": "library", "name": ""});
        assert_eq!(player(now.clone()).plays(&Source::Library), Some(false));
        now["source"] = json!({"kind": "album", "name": "Gym"});
        let by = |artist: &str| Source::Album { artist: artist.into(), album: "Gym".into() };
        assert_eq!(player(now.clone()).plays(&by("Juno")), None, "nobody knows whose it is");
        (now["album"], now["album_artist"]) = ("Gym".into(), "Juno".into());
        let playing = player(now.clone());
        assert_eq!((playing.plays(&by("Juno")), playing.plays(&by("Milo"))), (Some(false), None));
        now["source"] = json!(null); // of another program
        assert_eq!(player(now).plays(&gym), None);
    }
}
