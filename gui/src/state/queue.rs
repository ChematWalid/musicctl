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
use super::selection::{Selectable, Selected, Selection};
use super::shared::Shared;
use super::undo::Undo;
use crate::args;
use crate::nav::Command;
use crate::text::count_tracks;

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
    /// Of the rows in which they are shown, under their headings.
    pub selection: Selection,
    /// That of `tracks`, once they are read.
    version: Option<i64>,
    /// A change is on its way.
    changing: bool,
}

impl Draggable for Queue {
    /// In the order in which they play.
    fn carries(&self, rows: &BTreeSet<usize>) -> Option<Dragged> {
        let all = self.tracks.value.as_deref().unwrap_or_default();
        let mut tracks: Vec<_> = rows.iter().filter_map(|&row| all.get(row)).collect();
        tracks.sort_by_key(|track| track.turn);
        let songs: Vec<_> = tracks.iter().filter_map(|track| track.named()).collect();
        let name = called(&tracks)?;
        let mut dragged = Dragged::named(name).from(Home::Queue(Selected::of(all, rows)));
        dragged.picked = (!songs.is_empty()).then(|| Picked::listed(songs));
        Some(dragged)
    }
}

/// What people call these songs; `None` without any.
fn called(tracks: &[&QueueTrack]) -> Option<String> {
    match tracks {
        [] => None,
        [track] => Some(track.title.clone()),
        tracks => Some(count_tracks(tracks.len())),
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

    pub fn remove(&mut self, ui: &Ui<'_>, shared: &Shared, ids: &[String]) {
        let done = format!("Removed {} from Up next", self.quoted(ids));
        self.change(ui, shared, [args!["remove"], ids.to_vec()].concat(), Some(done));
    }

    /// Moves the songs `ids` together into the gap before the place `gap`, from 0. Returns whether they were elsewhere.
    pub fn move_to(&mut self, ui: &Ui<'_>, shared: &Shared, ids: &[String], gap: usize) -> bool {
        let tracks = self.tracks.value.iter().flatten().zip(1..);
        let positions: Vec<_> = tracks.filter(|(it, _)| ids.contains(&it.id)).map(|(_, at)| at).collect();
        let Some(to) = move_target(&positions, gap) else { return false };
        let done = format!("Moved {}", self.quoted(ids));
        let action = [args!["move"], ids.to_vec(), args![to.to_string()]].concat();
        self.change(ui, shared, action, Some(done));
        true
    }

    /// Moves them to directly behind the song that plays.
    pub fn play_next(&mut self, ui: &mut Ui<'_>, shared: &Shared, ids: &[String]) {
        let current = self.tracks.value.iter().flatten().position(|track| track.current);
        if current.is_some_and(|current| !self.move_to(ui, shared, ids, current + 1)) {
            let who = if ids.len() == 1 { "It plays" } else { "They play" };
            message(ui, format_args!("{who} next already")).key("edit");
        }
    }

    /// Moves these `entries` into the gap before the place `gap`, if they are still there.
    pub fn reorder(&mut self, ui: &Ui<'_>, shared: &Shared, entries: &Selected, gap: usize) {
        let tracks = self.tracks.value.as_deref().unwrap_or_default();
        let ids: Vec<_> = entries.rows_in(tracks).into_iter().map(|row| tracks[row].id.clone()).collect();
        self.move_to(ui, shared, &ids, gap);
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

    /// The songs `ids` in a sentence.
    fn quoted(&self, ids: &[String]) -> String {
        let of = |id: &String| self.tracks.value.iter().flatten().find(|track| track.id == *id);
        match ids {
            [id] => format!("“{}”", of(id).map_or("", |track| &track.title)),
            ids => count_tracks(ids.len()),
        }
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
