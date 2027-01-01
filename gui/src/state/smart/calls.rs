//! What can be done to the rules and their playlists.

use cpui::Ui;

use super::{DELETE, Doomed, Draft, Rule, Smart, Unsaved};
use crate::args;
use crate::nav::{Command, Page};
use crate::state::client::Client;
use crate::state::envelope::Envelope;
use crate::state::job_report::report;
use crate::state::library::{Playlist, Source};
use crate::state::message::message;
use crate::state::playlists::stored_name;
use crate::state::problem::Problem;
use crate::state::shared::Shared;
use crate::state::undo::Undo;
use crate::text::count_tracks;

/// Title of the job that fills the playlist `name`.
pub fn rebuild_title(name: &str) -> String {
    format!("Update {name}")
}

pub const REBUILD_ALL: &str = "Update smart playlists";

impl Smart {
    pub fn read(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if self.rules.is_new() && !self.rules.loading {
            shared.read(ui, &mut self.rules, |model| &mut model.smart.rules, args!["smart", "list"]);
        }
        if !self.rules.loading
            && let Some(name) = self.wanted.take()
            && let Some(rule) = self.rules.value.iter().flatten().find(|rule| rule.name == name)
        {
            self.write(rule.clone(), false);
        }
    }

    pub fn read_starters(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if self.starters.is_new() {
            let args = args!["smart", "starters"];
            shared.read(ui, &mut self.starters, |model| &mut model.smart.starters, args);
        }
    }

    /// Begins to write `rule`.
    pub fn write(&mut self, rule: Rule, is_new: bool) {
        self.put_aside();
        self.draft = Some(Draft::new(rule, is_new));
    }

    /// Whether a rule is written, or will be once the rules are known.
    pub fn is_writing(&self) -> bool {
        self.draft.is_some() || self.wanted.is_some()
    }

    pub fn put_aside(&mut self) {
        self.wanted = None;
        self.aside = self.draft.take().and_then(Draft::unsaved);
    }

    pub fn restore(&mut self, unsaved: Unsaved) {
        self.put_aside();
        self.draft = Some(unsaved.draft());
    }

    pub fn offer_what_was_put_aside(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let Some(unsaved) = self.aside.take() else { return };
        let done = format!("Left {} without saving", unsaved.name());
        shared.undo = Some(Undo::Rule(Box::new(unsaved)));
        message(ui, done).action("Undo", Command::Undo).key("edit");
    }

    /// Asks whether to delete the rule `name`, which has filled a playlist if it is `built`.
    pub fn ask_to_delete(&mut self, ui: &mut Ui<'_>, name: String, built: bool) {
        self.doomed = Doomed { name, built, with_playlist: false };
        ui.open_dialog(DELETE);
    }

    /// The rules or their playlists may have changed.
    pub fn reload(&mut self) {
        self.rules.reload();
    }

    /// The rule `sent` is saved. What was changed in it since stays in the editor.
    fn saved(&mut self, sent: &Rule) {
        self.rules.reload();
        if let Some(draft) = self.draft.take_if(|draft| draft.rule != *sent) {
            self.draft = Some(draft.after_saving(sent));
        } else {
            self.draft = None;
        }
    }

    /// The rule `sent` cannot be saved. Returns why if it is not in the editor any more.
    fn refused(&mut self, sent: &Rule, error: Problem) -> Option<Problem> {
        match self.draft.as_mut().filter(|draft| draft.rule.name == sent.name) {
            Some(draft) => {
                draft.error = Some(error);
                None
            }
            None => Some(error),
        }
    }
}

impl Shared {
    /// The name of the rule that fills `playlist`.
    pub fn rule_of(&self, playlist: &str) -> Option<String> {
        self.known_playlists().iter().find(|known| known.name == playlist)?.rule.clone()
    }

    /// The playlist that the rule of this name fills.
    pub fn filled_by(&self, rule: &str) -> Option<&Playlist> {
        self.known_playlists().iter().find(|playlist| playlist.rule.as_deref() == Some(rule))
    }

    /// Opens the editor with the rule of this name.
    pub fn edit_rule(&mut self, ui: &mut Ui<'_>, rule: String) {
        self.later(ui, move |model, _| {
            model.smart.wanted = Some(rule);
            model.page = Page::Smart;
        });
    }

    /// Shows the playlist that `rule` fills, and fills it first if that was never done.
    pub fn open_smart(&mut self, ui: &mut Ui<'_>, rule: &Rule) {
        let name = rule.name.clone();
        if rule.tracks.is_some() {
            self.later(ui, |model, ui| model.open(ui, Source::Playlist(name)));
        } else {
            self.build_smart(ui, name, true);
        }
    }

    pub fn rebuild_smart(&mut self, ui: &Ui<'_>, name: String) {
        self.build_smart(ui, name, false);
    }

    /// Nothing opens unless the user still waits for it here.
    fn build_smart(&mut self, ui: &Ui<'_>, name: String, open: bool) {
        let args = args!["smart", "refresh", "--", name.as_str()];
        let title = rebuild_title(&name);
        self.start(ui, title.clone(), args, move |model, ui, result| {
            model.smart.reload();
            let Some(envelope) = result.as_ref().ok().filter(|e| e.ok) else {
                report(model, ui, &title, result);
                return;
            };
            let found = envelope.data[0]["tracks"].as_u64().unwrap_or_default();
            let done = format!("{name} has {} now", count_tracks(found as usize));
            model.shared.changed(ui, &name, &done);
            if open && model.page == Page::Smart {
                model.open(ui, Source::Playlist(name));
            }
        });
    }

    pub fn rebuild_all_smart(&mut self, ui: &mut Ui<'_>) {
        let text = "Their songs are replaced by what the rules find now. \
                    Each playlist's “More” menu can undo it.";
        self.ask(ui, "Update all smart playlists?", text, "Update", |model, ui| {
            model.shared.run(ui, REBUILD_ALL, args!["smart", "refresh"]);
        });
    }

    /// Saves the rule and fills its playlist. What is wrong with it goes to the editor.
    ///
    /// A new one is not saved over a playlist that has the name that Tarab makes of the typed one.
    pub fn save_smart(&mut self, ui: &Ui<'_>, draft: &Draft) {
        let (rule, typed) = (draft.rule.clone(), draft.rule.name.trim().to_owned());
        if !draft.is_new {
            self.write_smart(ui, &rule);
            return;
        }
        self.hold();
        let name = typed.clone();
        let ask = move |client: &dyn Client| stored_name(client, &name);
        self.call(ui, ask, move |model, ui, stored| {
            model.shared.release();
            let Smart { draft: Some(draft), rules, .. } = &mut model.smart else { return };
            match stored {
                Ok(stored) => draft.stored = Some((typed, stored)),
                Err(error) => {
                    draft.error = Some(error);
                    return;
                }
            }
            let rules = rules.value.as_deref().unwrap_or_default();
            if draft.taken(model.shared.known_playlists(), rules).is_empty() {
                model.shared.write_smart(ui, &rule);
            }
        });
    }

    /// The rule may be spelled as an older one that only differs in case.
    fn write_smart(&mut self, ui: &Ui<'_>, rule: &Rule) {
        let args = args!["smart", "save", format!("--rule={}", rule.json()), "--", rule.name.trim()];
        let (name, sent) = (rule.name.trim().to_owned(), rule.clone());
        self.change(ui, args, move |model, ui, result| {
            match result.map_err(Problem::from).and_then(Envelope::worked) {
                Ok(saved) => {
                    let name = saved.data["name"].as_str().unwrap_or(&name).to_owned();
                    model.smart.saved(&sent);
                    model.shared.rebuild_smart(ui, name);
                }
                Err(error) => {
                    if let Some(untold) = model.smart.refused(&sent, error) {
                        model.shared.error = Some(untold);
                    }
                }
            }
        });
    }

    /// Deletes the rule `name`, and what it filled if `playlist`.
    pub fn delete_smart(&mut self, ui: &Ui<'_>, name: &str, playlist: bool) {
        if playlist {
            let args = args!["smart", "delete", "--playlist", "--", name];
            let done = format!("Deleted the rule and the playlist {name}. Undo brings the playlist back.");
            self.edit_then(ui, name, args, |_| done, |model, _, _| model.smart.reload());
        } else {
            let done = format!("Deleted the rule of {name}");
            self.act_then(ui, args!["smart", "delete", "--", name], done, |model, _| model.smart.reload());
        }
    }
}
