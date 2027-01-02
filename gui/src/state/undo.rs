//! What Undo takes back.

use cpui::Ui;
use serde_json::Value;

use super::library::Source;
use super::model::Model;
use super::queue::Queue;
use super::several::called;
use super::shared::Shared;
use super::smart::Unsaved;
use super::suggestions::Suggestions;
use crate::args;

/// What was changed last.
#[derive(Clone, Debug, PartialEq)]
pub enum Undo {
    /// Of one change.
    Playlists(Vec<String>),
    /// Those of this file.
    Tags(String),
    /// The lyrics of this file.
    Lyrics(String),
    /// What plays next.
    Queue,
    /// The suggestion with this address was dismissed.
    Dismissed(String),
    Rule(Box<Unsaved>),
    /// The themes, and which one is on.
    Themes,
}

impl Shared {
    /// Restores what was changed last; for a playlist, tags, lyrics or the queue a second time, the change itself.
    pub fn undo(&mut self, ui: &mut Ui<'_>, queue: &mut Queue, suggestions: &Suggestions) {
        match self.undo.clone() {
            Some(Undo::Playlists(playlists)) if !self.editing => self.undo_in(ui, playlists, "Redo"),
            Some(Undo::Tags(file)) if !self.editing => self.undo_tags(ui, file),
            Some(Undo::Lyrics(file)) if !self.editing => self.undo_lyrics(ui, file),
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
