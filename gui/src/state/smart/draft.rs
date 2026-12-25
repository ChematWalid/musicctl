//! A rule while it is written, with the tracks it finds.

use std::time::Duration;

use cpui::Ui;
use serde_json::Value;

use super::{Preview, Rule};
use crate::args;
use crate::state::client::Client;
use crate::state::library::{Playlist, Source, tracks};
use crate::state::loaded::{Answer, Loaded, answer};
use crate::state::problem::Problem;
use crate::state::shared::Shared;

/// How long nothing must change before the tracks are looked up.
const PAUSE: Duration = Duration::from_millis(400);

pub struct Draft {
    pub rule: Rule,
    begun: Rule,
    pub is_new: bool,
    /// Why it could not be saved.
    pub error: Option<Problem>,
    /// A name that was typed, and what musicctl makes of it.
    pub stored: Option<(String, String)>,
    pub preview: Loaded<Preview>,
    /// The rule of the last frame and the one previewed, as JSON.
    written: String,
    previewed: String,
    /// When the rule changed last.
    changed: Duration,
    /// What the library has, for the fields that name it.
    pub genres: Loaded<Vec<String>>,
    pub artists: Loaded<Vec<String>>,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Unsaved {
    rule: Rule,
    begun: Rule,
    is_new: bool,
}

impl Unsaved {
    pub fn name(&self) -> &str {
        if self.is_new { "the new smart playlist" } else { &self.rule.name }
    }

    pub fn draft(self) -> Draft {
        Draft { begun: self.begun, ..Draft::new(self.rule, self.is_new) }
    }
}

impl Draft {
    /// The name of the rule before anything was changed: each has an editor of its own.
    pub fn began_as(&self) -> &str {
        &self.begun.name
    }

    pub fn is_changed(&self) -> bool {
        self.rule != self.begun
    }

    pub fn unsaved(self) -> Option<Unsaved> {
        let Draft { rule, begun, is_new, .. } = self;
        (rule != begun).then_some(Unsaved { rule, begun, is_new })
    }

    /// The same after the rule `sent` was saved, which it was before: only what differs from that is unsaved. A rule
    /// with another name is another one.
    pub fn after_saving(self, sent: &Rule) -> Draft {
        if self.rule.name != sent.name {
            return self;
        }
        Draft { begun: sent.clone(), is_new: false, error: None, ..self }
    }

    pub fn new(rule: Rule, is_new: bool) -> Draft {
        Draft {
            begun: rule.clone(),
            rule,
            is_new,
            error: None,
            stored: None,
            preview: Loaded::default(),
            written: String::new(),
            previewed: String::new(),
            changed: Duration::ZERO,
            genres: Loaded::default(),
            artists: Loaded::default(),
        }
    }

    /// Why a new rule cannot have its name; empty if it can.
    pub fn taken(&self, playlists: &[Playlist], rules: &[Rule]) -> String {
        let typed = self.rule.name.trim();
        let stored = self.stored.as_ref().filter(|(of, stored)| of == typed && stored != typed);
        let name = stored.map_or(typed, |(_, stored)| stored);
        let same = |other: &str| self.is_new && other.to_lowercase() == name.to_lowercase();
        let why = if rules.iter().any(|rule| same(&rule.name)) {
            "There is a smart playlist of this name."
        } else if playlists.iter().any(|list| same(&list.name)) {
            "There is a playlist of this name. The rule would replace its songs."
        } else {
            return String::new();
        };
        if stored.is_some() { format!("It is saved as “{name}”. {why}") } else { why.into() }
    }

    /// Looks up the tracks when the rule has not changed for a moment.
    ///
    /// Only the first line is told: the rest points at a column, for which there is no room.
    pub fn look(&mut self, ui: &mut Ui<'_>, shared: &Shared) {
        let rule = self.rule.json();
        if rule == self.previewed {
            return;
        }
        let first = self.written.is_empty();
        if rule != self.written {
            (self.written, self.changed) = (rule.clone(), ui.elapsed());
        }
        let passed = ui.elapsed().saturating_sub(self.changed);
        if passed < PAUSE && !first {
            ui.request_repaint_after(PAUSE - passed);
            return;
        }
        self.previewed = rule;
        let (request, asked) = (self.preview.begin(), self.previewed.clone());
        let args = args!["smart", "preview", format!("--rule={}", self.previewed)];
        shared.call(
            ui,
            move |client| answer(client.command(&args)),
            move |model, _, mut found: Answer<Preview>| {
                let first = |error: Problem| error.lines().next().map(str::to_owned);
                let error = found.error.take().and_then(first);
                found.error = error.map(|e| e.trim_start_matches("Smart playlist '': ").into());
                if let Some(draft) = model.smart.draft.as_mut().filter(|draft| draft.previewed == asked) {
                    draft.preview.finish(request, found);
                }
            },
        );
    }

    /// What the library has, for the fields that name it. Without it they take typed text only.
    pub fn read_choices(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if !self.genres.is_new() {
            return;
        }
        let (genres, artists) = (self.genres.begin(), self.artists.begin());
        let read = |client: &dyn Client| {
            let stats = client.command(&args!["stats", "all"]).map_err(Problem::from);
            let stats = stats.and_then(|e| e.data_or_problem::<Value>());
            let rows = |stats: &Value| stats["genres"].as_array().cloned().unwrap_or_default();
            let names = stats.map(|stats| {
                let names =
                    rows(&stats).into_iter().filter_map(|row| Some(row["genre"].as_str()?.to_owned()));
                names.filter(|name| !name.is_empty()).collect::<Vec<_>>()
            });
            let artists = tracks(client, &Source::Library, "").map(|tracks| {
                let mut names: Vec<_> = tracks.into_iter().map(|track| track.artist).collect();
                names.retain(|name| !name.is_empty());
                names.sort_by_key(|name| name.to_lowercase());
                names.dedup();
                names
            });
            (names, artists)
        };
        shared.call(ui, read, move |model, _, (found, by)| {
            if let Some(draft) = &mut model.smart.draft {
                draft.genres.finish(genres, found.into());
                draft.artists.finish(artists, by.into());
            }
        });
    }
}
