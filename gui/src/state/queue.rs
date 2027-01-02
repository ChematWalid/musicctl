//! What plays before and after this song: the list of the player, as it says. The window has no
//! order of its own.

use std::collections::BTreeSet;

use cpui::Ui;
use serde::Deserialize;

use super::client::{Client, Playback, Repeat};
use super::dragging::{Draggable, Dragged, Home};
use super::loaded::Loaded;
use super::message::message;
use super::model::Model;
use super::picked::{Named, Picked};
use super::pipeline::move_target;
use super::selection::{Selectable, Selected};
use super::shared::Shared;
use super::undo::Undo;
use crate::args;
use crate::nav::Command;

/// A song in the player's list.
#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct QueueTrack {
    /// Stays with this entry when others move; the same song may be there twice.
    pub id: String,
    /// `None` for a song that is not in the library.
    pub file: Option<String>,
    pub label: String,
    pub artist: String,
    /// Each one that the file names; empty for a song that is not in the library.
    pub artists: Vec<String>,
    pub title: String,
    /// Seconds.
    pub duration: u32,
    /// It is in the player now.
    pub current: bool,
    /// 0 for that one, 1 for the next; `None` for a song that does not come.
    pub turn: Option<usize>,
    /// The user put it there: it does not come from the list that was played.
    pub added: bool,
    /// The playlist that was played, if it was one.
    pub source: String,
}

/// The one in the player stays where it is.
impl Selectable for QueueTrack {
    fn key(&self) -> Option<&str> {
        (!self.current).then_some(&self.id)
    }
}

/// Where songs are added.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Place {
    /// After this song.
    Next,
    /// After all that was added before.
    End,
}

#[derive(Default)]
pub struct Queue {
    pub tracks: Loaded<Vec<QueueTrack>>,
    /// That of `tracks`, once they are read.
    version: Option<i64>,
    /// A change is on its way.
    changing: bool,
}

impl Draggable for Queue {
    fn carries(&self, rows: &BTreeSet<usize>) -> Option<Dragged> {
        let tracks = self.tracks.value.as_deref().unwrap_or_default();
        let track = tracks.get(*rows.first()?)?;
        let dragged = track
            .named()
            .map_or_else(|| Dragged::named(track.title.clone()), |song| Dragged::new(Picked::song(song)));
        Some(dragged.from(Home::Queue(Selected::of(tracks, rows))))
    }
}

impl QueueTrack {
    /// It as a song of the library, if it is one.
    pub fn named(&self) -> Option<Named> {
        let QueueTrack { file, label, title, .. } = self;
        Some(Named { file: file.clone()?, label: label.clone(), title: title.clone() })
    }
}

impl Queue {
    /// Notices from what the player says that the list is another one.
    pub fn follow(&mut self, now: &Playback) {
        if self.version == now.queue_version {
            return;
        }
        self.version = now.queue_version;
        match self.version {
            Some(_) => self.tracks.reload(),
            None => self.tracks.clear(),
        }
    }

    /// Reads the list if it is another one. For every frame that shows it.
    pub fn read(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if self.is_known() && self.tracks.is_new() && !self.tracks.loading {
            shared.read(ui, &mut self.tracks, |model| &mut model.queue.tracks, args!["player", "queue"]);
        }
    }

    /// Whether there is a list: only mpv has one.
    pub fn is_known(&self) -> bool {
        self.version.is_some()
    }

    /// The song that comes after this one by itself.
    pub fn next(&self, repeat: Option<Repeat>) -> Option<&QueueTrack> {
        let tracks = self.tracks.value.as_ref()?;
        let turn = usize::from(repeat != Some(Repeat::One));
        tracks.iter().find(|track| track.turn == Some(turn))
    }

    /// Plays the song `id` now.
    pub fn jump(&mut self, ui: &Ui<'_>, shared: &Shared, id: &str) {
        self.change(ui, shared, args!["jump", id], None);
    }

    pub fn remove(&mut self, ui: &Ui<'_>, shared: &Shared, id: &str) {
        let done = format!("Removed “{}” from Up next", self.title(id));
        self.change(ui, shared, args!["remove", id], Some(done));
    }

    /// Moves the song `id` into the gap before the place `gap`, from 0.
    pub fn move_to(&mut self, ui: &Ui<'_>, shared: &Shared, id: &str, gap: usize) {
        let place = self.tracks.value.iter().flatten().position(|track| track.id == id);
        let Some(position) = place.and_then(|place| move_target(&[place + 1], gap)) else { return };
        let done = format!("Moved “{}”", self.title(id));
        self.change(ui, shared, args!["move", id, position.to_string()], Some(done));
    }

    /// Moves these `entries` into the gap before the place `gap`, if they are still there.
    pub fn reorder(&mut self, ui: &Ui<'_>, shared: &Shared, entries: &Selected, gap: usize) {
        let tracks = self.tracks.value.as_deref().unwrap_or_default();
        let id = entries.rows_in(tracks).first().map(|&row| tracks[row].id.clone());
        if let Some(id) = id {
            self.move_to(ui, shared, &id, gap);
        }
    }

    /// Takes out all that comes after this song.
    pub fn clear(&mut self, ui: &Ui<'_>, shared: &Shared) {
        self.change(ui, shared, args!["clear"], Some("Nothing plays after this song now".into()));
    }

    /// Takes the last change back; a second time, does it again.
    pub fn undo(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if !self.changing {
            self.run(ui, shared, args!["undo"], |ui| {
                let toast = message(ui, "Undid the last change of what plays next").success();
                toast.action("Redo", Command::Undo).key("edit");
            });
        }
    }

    /// Adds the songs that the pipeline `songs` picks, which people call `what`. When nothing plays,
    /// they play.
    pub fn add(ui: &Ui<'_>, shared: &Shared, songs: &str, what: &str, place: Place) {
        let (option, done) = match place {
            Place::Next => ("--next", format!("Playing next: {what}")),
            Place::End => ("--queue", format!("Added to the queue: {what}")),
        };
        let args = args!["query", "--", format!("{songs} | play --background {option}")];
        let add = move |client: &dyn Client| {
            let envelope = client.command(&args)?;
            let player = envelope.started_player();
            if player.is_some() {
                client.own_player(player);
            }
            let plays = player.is_some();
            envelope.worked().map(|_| plays)
        };
        shared.call(ui, add, move |model, ui, result| {
            match result {
                Ok(true) => {}
                Ok(false) => changed(model, ui, &done),
                Err(error) => model.shared.error = Some(error),
            }
            model.shared.control(ui, args!["status"]);
        });
    }

    /// Whether the list is the present one, and no change of it is on its way.
    pub fn is_settled(&self) -> bool {
        !self.changing && !self.tracks.loading && !self.tracks.is_new()
    }

    fn title(&self, id: &str) -> &str {
        let tracks = self.tracks.value.as_deref().unwrap_or_default();
        tracks.iter().find(|track| track.id == id).map_or("", |track| &track.title)
    }

    /// Changes the list that is shown; not while that is an old one, whose places are wrong.
    fn change(&mut self, ui: &Ui<'_>, shared: &Shared, action: Vec<String>, done: Option<String>) {
        if !self.is_settled() {
            return;
        }
        self.run(ui, shared, action, move |ui| {
            if let Some(done) = done {
                offer_undo(ui, &done);
            }
        });
    }

    /// The song may be gone since the list was read.
    fn run(
        &mut self,
        ui: &Ui<'_>,
        shared: &Shared,
        action: Vec<String>,
        then: impl FnOnce(&mut Ui<'_>) + Send + 'static,
    ) {
        self.changing = true;
        let jumps = action[0] == "jump";
        let args = [args!["player", "queue"], action].concat();
        shared.call(
            ui,
            move |client| client.command(&args)?.data_or_problem::<Playback>(),
            move |model, ui, result| {
                model.queue.changing = false;
                match result {
                    Ok(now) => {
                        model.playback(ui, now);
                        if !jumps {
                            model.shared.undo = Some(Undo::Queue);
                        }
                        then(ui);
                    }
                    Err(error) => {
                        model.queue.tracks.reload();
                        model.shared.player_failed(ui, error);
                    }
                }
            },
        );
    }
}

fn changed(model: &mut Model, ui: &mut Ui<'_>, done: &str) {
    model.shared.undo = Some(Undo::Queue);
    offer_undo(ui, done);
}

/// It has the key of every change: an older toast would undo the newer change.
fn offer_undo(ui: &mut Ui<'_>, done: &str) {
    message(ui, done).success().action("Undo", Command::Undo).key("edit");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_comes_next_depends_on_repeat() {
        let track = |(title, turn): (&str, Option<usize>)| QueueTrack {
            title: title.into(),
            turn,
            ..QueueTrack::default()
        };
        let mut queue = Queue::default();
        let mut next = |turns: [Option<usize>; 2], repeat| {
            queue.tracks.value = Some(["a", "b"].into_iter().zip(turns).map(track).collect());
            queue.next(repeat).map(|track| track.title.clone())
        };
        assert_eq!(next([Some(0), Some(1)], None).as_deref(), Some("b"));
        assert_eq!(next([None, Some(0)], Some(Repeat::Off)), None);
        assert_eq!(next([Some(1), Some(0)], Some(Repeat::All)).as_deref(), Some("a"));
        assert_eq!(next([None, Some(0)], Some(Repeat::One)).as_deref(), Some("b"));
    }
}
