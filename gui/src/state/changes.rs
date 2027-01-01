//! Commands that change something: what they say when they are done, and undo.

use std::fmt::Display;

use cpui::Ui;
use serde_json::Value;

use super::envelope::Envelope;
use super::job_report::report;
use super::library::Source;
use super::message::{Toast, message};
use super::model::Model;
use super::problem::Problem;
use super::queue::Queue;
use super::several::called;
use super::shared::{Shared, Undo};
use super::suggestions::Suggestions;
use crate::args;
use crate::nav::Command;
use crate::text::count_tracks;

impl Shared {
    /// Says `done` with a button that opens `playlist`. One such message shows at a time.
    pub(super) fn offer_playlist<'u, 'a>(
        &mut self,
        ui: &'u mut Ui<'a>,
        playlist: &str,
        done: impl Display,
    ) -> Toast<'u, 'a> {
        self.offered = Some(playlist.to_owned());
        message(ui, done).success().action("Open", Command::OpenOffered).key("open")
    }

    /// Runs a command that cannot be undone, and says `done`.
    pub fn act(&mut self, ui: &Ui<'_>, args: Vec<String>, done: impl Into<String>) {
        self.act_then(ui, args, done, |_, _| {});
    }

    pub fn act_then(
        &mut self,
        ui: &Ui<'_>,
        args: Vec<String>,
        done: impl Into<String>,
        then: impl FnOnce(&mut Model, &mut Ui<'_>) + Send + 'static,
    ) {
        let done = done.into();
        self.change(ui, args, move |model, ui, result| {
            model.shared.stale = true;
            match result {
                Ok(e) if e.ok => {
                    let toast = message(ui, done).success();
                    let way = e.meta.actions.iter().find_map(|action| model.shared.remedy(*action));
                    let toast = match way {
                        Some((name, command)) => toast.action(name, command),
                        None => toast,
                    };
                    drop(match e.meta.warnings.as_slice() {
                        [] => toast,
                        warnings => toast.description(warnings.join("\n")).persistent(),
                    });
                    then(model, ui);
                }
                Ok(e) => model.shared.refused(e.problem()),
                Err(error) => model.shared.refused(error.into()),
            }
        });
    }

    /// Says `why` nothing was done. A setting may be shown as if it was.
    fn refused(&mut self, why: Problem) {
        self.options.reload();
        self.error = Some(why);
    }

    /// Runs a command that changes `playlist`; its toast offers to undo that.
    pub fn edit(&mut self, ui: &Ui<'_>, playlist: &str, args: Vec<String>, done: impl Into<String>) {
        let done = done.into();
        self.edit_then(ui, playlist, args, |_| done, |_, _, _| {});
    }

    /// The same for a command that changes all of these `playlists`.
    pub(super) fn edit_all(&mut self, ui: &Ui<'_>, playlists: Vec<String>, args: Vec<String>, done: String) {
        self.change(ui, args, move |model, ui, result| {
            model.shared.edited(ui, playlists, &done, "Undo", result);
        });
    }

    /// `done` and `then` get the playlist's name as it was saved: Tarab changes one that no file can have.
    pub fn edit_then(
        &mut self,
        ui: &Ui<'_>,
        playlist: &str,
        args: Vec<String>,
        done: impl FnOnce(&str) -> String + Send + 'static,
        then: impl FnOnce(&mut Model, &mut Ui<'_>, String) + Send + 'static,
    ) {
        let playlist = playlist.to_owned();
        self.change(ui, args, move |model, ui, result| {
            let saved = result.as_ref().ok().and_then(|e| e.data["playlist"].as_str());
            let saved = saved.unwrap_or(&playlist).to_owned();
            if model.shared.edited(ui, vec![saved.clone()], &done(&saved), "Undo", result) {
                then(model, ui, saved);
            }
        });
    }

    /// Runs `args`, which add songs to `playlist` where the setting `library.add_to` says, and tells how many are
    /// new there.
    ///
    /// When nothing was changed there is no Undo, which would take back an older change.
    pub fn add_songs(&mut self, ui: &Ui<'_>, playlist: &str, args: Vec<String>) {
        let playlist = playlist.to_owned();
        self.change(ui, args, move |model, ui, result| {
            let shared = &mut model.shared;
            let saved = result.as_ref().ok().and_then(|e| e.data["actions"][0]["playlist"].as_str());
            let playlist = saved.map_or(playlist, str::to_owned);
            let added = result.as_ref().ok().filter(|e| e.ok).and_then(|e| added(&e.data));
            match added {
                Some((0, skipped)) => {
                    let there = if skipped == 1 { "It is" } else { "They are" };
                    message(ui, format!("{there} in {playlist} already")).key("edit");
                }
                _ => {
                    let songs = added.map_or("songs".to_owned(), |(added, _)| count_tracks(added));
                    shared.edited(
                        ui,
                        vec![playlist.clone()],
                        &format!("Added {songs} to {playlist}"),
                        "Undo",
                        result,
                    );
                }
            }
        });
    }

    /// Restores what was changed last; for a playlist, tags or the queue a second time, the change itself.
    pub fn undo(&mut self, ui: &mut Ui<'_>, queue: &mut Queue, suggestions: &Suggestions) {
        match self.undo.clone() {
            Some(Undo::Playlists(playlists)) if !self.editing => self.undo_in(ui, playlists, "Redo"),
            Some(Undo::Tags(file)) if !self.editing => self.undo_tags(ui, file),
            Some(Undo::Themes) if !self.editing => self.undo_themes(ui),
            Some(Undo::Queue) => queue.undo(ui, self),
            Some(Undo::Dismissed(url)) => suggestions.restore(ui, self, url),
            _ => {}
        }
    }

    /// Restores all of these `playlists` as they were before their last change.
    pub fn undo_in(&mut self, ui: &mut Ui<'_>, playlists: Vec<String>, next: &'static str) {
        let args = [args!["undo", "--"], playlists.clone()].concat();
        self.change(ui, args, move |model, ui, result| {
            let data = result.as_ref().map_or(&Value::Null, |envelope| &envelope.data);
            let all = data["undone"].as_array().map_or(std::slice::from_ref(data), Vec::as_slice);
            let name = |(i, before): (usize, &String)| {
                let now = all.get(i).and_then(|undone| undone["playlist"].as_str());
                now.unwrap_or(before).to_owned()
            };
            let restored: Vec<_> = playlists.iter().enumerate().map(name).collect();
            let what = if restored.len() > 2 { called(&restored) } else { restored.join(" and ") };
            let done = format!("Undid the last change of {what}");
            if model.shared.edited(ui, restored.clone(), &done, next, result) {
                let pairs = playlists.into_iter().zip(restored);
                pairs.filter(|(before, now)| before != now).for_each(|pair| model.follow_name(ui, pair));
            }
        });
    }

    /// Offers to undo a change that a job made to `playlist`.
    pub fn changed(&mut self, ui: &mut Ui<'_>, playlist: &str, done: &str) {
        self.stale = true;
        self.undo = Some(Undo::Playlists(vec![playlist.to_owned()]));
        message(ui, done).success().action("Undo", Command::Undo).key("edit");
    }

    /// Reports a finished change; false when it failed.
    ///
    /// The list is read again after an error too: part of the change may have been made. All changes have one
    /// key: an older toast would undo the newer change.
    fn edited(
        &mut self,
        ui: &mut Ui<'_>,
        playlists: Vec<String>,
        done: &str,
        next: &str,
        result: Result<Envelope, String>,
    ) -> bool {
        self.stale = true;
        match result.map_err(Problem::from).and_then(Envelope::worked) {
            Ok(envelope) => {
                if let Some(why) = nothing_done(&envelope.data, &playlists[0]) {
                    message(ui, why).key("edit");
                    return true;
                }
                let changed = names(&envelope.data["changed"]);
                self.undo = Some(Undo::Playlists(if changed.is_empty() { playlists } else { changed }));
                let mut notes = envelope.meta.warnings.clone();
                notes.extend(counts(&envelope.data));
                let keep = !envelope.meta.warnings.is_empty();
                let toast = message(ui, done).success().action(next, Command::Undo).key("edit");
                let toast = if notes.is_empty() { toast } else { toast.description(notes.join("\n")) };
                if keep {
                    toast.persistent();
                }
                true
            }
            Err(error) => {
                self.error = Some(error);
                false
            }
        }
    }
}

impl Model {
    /// A playlist has the name again that it had `before`, or another one.
    fn follow_name(&mut self, ui: &mut Ui<'_>, (before, now): (String, String)) {
        self.shared.renamed.push((before.clone(), now.clone()));
        if self.browse.source == Source::Playlist(before) {
            self.open(ui, Source::Playlist(now));
        }
    }
}

/// A list of names in an answer.
fn names(data: &Value) -> Vec<String> {
    data.as_array().into_iter().flatten().filter_map(|name| name.as_str().map(str::to_owned)).collect()
}

/// Says how saving the playlist `name` went; a part of it may be missing.
pub(super) fn report_saved(model: &mut Model, ui: &mut Ui<'_>, name: &str, result: Result<Envelope, String>) {
    let import = result.as_ref().ok().and_then(|e| e.data["imports"].get(0));
    let saved = import.and_then(|it| it["playlist"].as_str()).unwrap_or(name).to_owned();
    let count = import.and_then(|it| it["added"].as_u64()).unwrap_or_default();
    if result.as_ref().is_ok_and(|e| e.ok) {
        model.shared.changed(ui, &saved, &format!("{saved} has {} now", count_tracks(count as usize)));
    } else {
        model.shared.stale = true;
        report(model, ui, &format!("Save {name}"), result);
    }
}

/// Says that `playlist` is as it was, when the command found nothing to change there. Undo would take back an older
/// change then.
fn nothing_done(data: &Value, playlist: &str) -> Option<String> {
    let reports = data["results"].as_object().or_else(|| data.as_object())?;
    let is_none = |key: &str| reports.values().next().is_some_and(|report| report[key].as_u64() == Some(0));
    if is_none("removed") {
        Some(format!("{playlist} has no duplicates"))
    } else {
        is_none("added").then(|| format!("All songs are in {playlist} already"))
    }
}

/// How many tracks a command added, and how many it left out.
fn added(data: &Value) -> Option<(usize, usize)> {
    let report = data["actions"].get(0).or_else(|| data["results"].as_object()?.values().next())?;
    let count = |key: &str| report[key].as_u64().map(|count| count as usize);
    Some((count("added")?, count("skipped")?))
}

/// The same in words, when some were left out.
fn counts(data: &Value) -> Option<String> {
    let (added, skipped) = added(data)?;
    let were = if skipped == 1 { "was" } else { "were" };
    (skipped > 0).then(|| format!("{added} added, {skipped} {were} there already"))
}
