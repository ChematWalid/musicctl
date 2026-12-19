//! A rule while it is written, with the tracks it finds.

use std::time::Duration;

use cpui::{IconName, Ui};
use serde_json::Value;

use crate::args;
use crate::components::problem::problem;
use crate::components::smart_rule_form::{Choices, rule_preview, smart_rule_form};
use crate::state::library::{Source, tracks};
use crate::state::loaded::{Answer, Loaded, answer};
use crate::state::shared::Shared;
use crate::state::smart::{Preview, Rule};
use crate::theme::{DISPLAY, size, space};

/// How long nothing must change before the tracks are looked up.
const PAUSE: Duration = Duration::from_millis(400);

pub struct Editor {
    pub rule: Rule,
    pub is_new: bool,
    /// Why it could not be saved.
    pub error: Option<String>,
    preview: Loaded<Preview>,
    /// The rule of the last frame and the one previewed, as JSON.
    written: String,
    previewed: String,
    /// When the rule changed last.
    changed: Duration,
    genres: Loaded<Vec<String>>,
    artists: Loaded<Vec<String>>,
}

pub enum EditorEvent {
    Close,
    Save,
}

impl Editor {
    pub fn new(rule: Rule, is_new: bool) -> Editor {
        Editor {
            rule,
            is_new,
            error: None,
            preview: Loaded::default(),
            written: String::new(),
            previewed: String::new(),
            changed: Duration::ZERO,
            genres: Loaded::default(),
            artists: Loaded::default(),
        }
    }

    /// `rules` are the saved ones.
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, rules: &[Rule]) -> Option<EditorEvent> {
        self.read_choices(ui, shared);
        self.look(ui, shared);
        let name = self.rule.name.trim();
        let same = |other: &str| self.is_new && other.to_lowercase() == name.to_lowercase();
        let taken = if rules.iter().any(|rule| same(&rule.name)) {
            "There is a smart playlist of this name."
        } else if shared.known_playlists().iter().any(|list| same(&list.name)) {
            "There is a playlist of this name. The rule would replace its tracks."
        } else {
            ""
        };
        let mut event = None;
        ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
            let back = ui.button("Back").icon(IconName::ArrowLeft).icon_only().ghost().tooltip("Back");
            if back.clicked() {
                event = Some(EditorEvent::Close);
            }
            let title = if self.is_new { "New smart playlist" } else { &self.rule.name };
            ui.title(title).font(DISPLAY).font_bold().truncate().w_fill();
            let ready = !name.is_empty() && taken.is_empty() && !shared.editing;
            let save = ui.button("Save and build").icon(IconName::Check).primary().disabled(!ready);
            if save.clicked() {
                event = Some(EditorEvent::Save);
                self.error = None;
            }
        });
        if let Some(error) = &self.error {
            problem(ui, error);
        }
        ui.text(self.rule.describe()).muted().w_fill();
        let options = |names: &Loaded<Vec<String>>| {
            names.value.iter().flatten().map(|name| (name.clone(), name.clone())).collect()
        };
        let choices = Choices {
            playlists: shared.playlist_options(),
            genres: options(&self.genres),
            artists: options(&self.artists),
        };
        ui.row().fill().gap(space::LARGE).children(|ui| {
            ui.scroll().fill().pr(space::LARGE).gap(space::MEDIUM).children(|ui| {
                smart_rule_form(ui, &mut self.rule, self.is_new.then_some(taken), &choices);
            });
            ui.vertical_separator();
            let narrow = ui.window_size().0 < size::DETAILS_FROM;
            let width = if narrow { size::DETAILS_NARROW } else { size::DETAILS };
            ui.column().w(width).h_fill().gap(space::SMALL).children(|ui| {
                rule_preview(ui, &self.preview, |ui, label| shared.covers.song(ui, label, size::COVER_ROW));
            });
        });
        event
    }

    /// Looks up the tracks when the rule has not changed for a moment.
    fn look(&mut self, ui: &mut Ui<'_>, shared: &Shared) {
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
        let request = self.preview.begin();
        let args = args!["smart", "preview", format!("--rule={}", self.previewed)];
        shared.call(
            ui,
            move |client| answer(client.command(&args)),
            move |gui, _, mut found: Answer<Preview>| {
                // The rest points at a column, for which there is no room.
                let first = |error: String| error.lines().next().map(str::to_owned);
                let error = found.error.take().and_then(first);
                found.error = error.map(|e| e.trim_start_matches("Smart playlist '': ").to_owned());
                if let Some(editor) = &mut gui.smart.editor {
                    editor.preview.finish(request, found);
                }
            },
        );
    }

    /// What the library has, for the fields that name it. Without it they take typed text only.
    fn read_choices(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if !self.genres.is_new() {
            return;
        }
        let (genres, artists) = (self.genres.begin(), self.artists.begin());
        let read = |client: &dyn crate::state::client::Client| {
            let stats = client.command(&args!["stats", "all"]).and_then(|e| e.data::<Value>());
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
        shared.call(ui, read, move |gui, _, (found, by)| {
            if let Some(editor) = &mut gui.smart.editor {
                editor.genres.finish(genres, found.into());
                editor.artists.finish(artists, by.into());
            }
        });
    }
}
