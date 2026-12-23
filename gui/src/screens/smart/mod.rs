//! Playlists that musicctl fills by rules: the list of them, and the editor of one.

mod editor;

use cpui::{IconName, Ui};

use self::editor::{Editor, EditorEvent};
use crate::args;
use crate::components::empty::empty_with;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::option_row::option_row;
use crate::components::smart_rule_card::{RuleEvent, smart_rule_card};
use crate::components::smart_rule_form::{DELETE, delete_form};
use crate::state::covers::Art;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::state::smart::{REBUILD_ALL, Rule, Starter, rebuild_title};
use crate::theme::{size, space};

#[derive(Default)]
pub struct Smart {
    rules: Loaded<Vec<Rule>>,
    starters: Loaded<Vec<Starter>>,
    /// The rule that is being written.
    editor: Option<Editor>,
    /// The rule that the dialog is about, and whether its playlist goes too.
    doomed: Rule,
    with_playlist: bool,
}

impl Smart {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        if self.rules.is_new() && !self.rules.loading {
            shared.read(ui, &mut self.rules, |g| &mut g.smart.rules, args!["smart", "list"]);
        }
        if let Some(editor) = &mut self.editor {
            let rules = self.rules.value.as_deref().unwrap_or_default();
            match ui.key("editor", |ui| editor.show(ui, shared, rules)) {
                Some(EditorEvent::Close) => self.editor = None,
                Some(EditorEvent::Save) => save(ui, shared, &editor.rule, editor.is_new),
                None => {}
            }
            return;
        }
        if self.starters.is_new() {
            shared.read(ui, &mut self.starters, |g| &mut g.smart.starters, args!["smart", "starters"]);
        }
        header(ui, "Smart playlists", "They fill themselves by your rules, e.g. “played most this month”.");
        let rules = self.rules.value.as_deref().unwrap_or_default();
        let mut begin = None;
        if !rules.is_empty() {
            ui.flow().w_fill().gap(space::SMALL).children(|ui| {
                let new = ui.button("New smart playlist").icon(IconName::Plus).primary().response();
                ui.dropdown_menu(&new).children(|ui| {
                    if ui.menu_item("From scratch").clicked() {
                        begin = Some(Rule::default());
                    }
                    ui.separator();
                    for starter in unused(&self.starters, rules) {
                        if ui.menu_item(&starter.name).clicked() {
                            begin = Some(from_starter(starter));
                        }
                    }
                });
                let all = ui.button("Rebuild all").icon(IconName::Refresh).outline();
                if all.disabled(shared.jobs.runs(REBUILD_ALL)).clicked() {
                    shared.rebuild_all_smart(ui);
                }
            });
        }
        let mut chosen = None;
        ui.scroll().fill().gap(space::SMALL).children(|ui| {
            loaded(ui, &self.rules, |ui, rules| {
                for rule in rules {
                    let busy = shared.jobs.runs(&rebuild_title(&rule.name)) || shared.jobs.runs(REBUILD_ALL);
                    // What is not built yet has no covers.
                    let art = match rule.tracks {
                        Some(_) => shared.covers.playlist(ui, &rule.name, size::COVER_ROW),
                        None => Art::None,
                    };
                    if let Some(event) = ui.key(&rule.name, |ui| smart_rule_card(ui, rule, &art, busy)) {
                        chosen = Some((rule.clone(), event));
                    }
                }
                if rules.is_empty() {
                    let about = "Begin with one of these, or from scratch. You can change everything.";
                    empty_with(ui, IconName::Star, "No smart playlists yet", about, |ui| {
                        loaded(ui, &self.starters, |ui, starters| {
                            for starter in starters {
                                ui.key(&starter.name, |ui| {
                                    if starter_card(ui, &starter.name, &starter.about) {
                                        begin = Some(from_starter(starter));
                                    }
                                });
                            }
                        });
                        if starter_card(ui, "From scratch", "Choose everything yourself.") {
                            begin = Some(Rule::default());
                        }
                    });
                }
            });
        });
        match chosen {
            Some((rule, RuleEvent::Open)) => shared.open_smart(ui, &rule),
            Some((rule, RuleEvent::Rebuild)) => shared.rebuild_smart(ui, rule.name),
            Some((rule, RuleEvent::Edit)) => self.editor = Some(Editor::new(rule, false)),
            Some((rule, RuleEvent::Delete)) => {
                (self.doomed, self.with_playlist) = (rule, false);
                ui.open_dialog(DELETE);
            }
            None => {}
        }
        if let Some(rule) = begin {
            self.editor = Some(Editor::new(rule, true));
        }
        if delete_form(ui, &self.doomed.name, self.doomed.tracks.is_some(), &mut self.with_playlist) {
            shared.delete_smart(ui, &self.doomed.name, self.with_playlist);
        }
    }

    /// The rules or their playlists may have changed.
    pub fn reload(&mut self) {
        self.rules.reload();
    }

    /// What was written in the editor is saved.
    pub fn saved(&mut self) {
        self.editor = None;
        self.rules.reload();
    }

    /// What was written in the editor cannot be saved.
    pub fn refused(&mut self, error: String) {
        if let Some(editor) = &mut self.editor {
            editor.error = Some(error);
        }
    }
}

fn starter_card(ui: &mut Ui<'_>, name: &str, about: &str) -> bool {
    let mut clicked = false;
    option_row(ui, name, about, |ui| {
        let button = ui.button("Use this").outline().small();
        clicked = button.aria_label(format_args!("Use {name}")).clicked();
    });
    clicked
}

/// The starters that no rule is named after.
fn unused<'a>(starters: &'a Loaded<Vec<Starter>>, rules: &'a [Rule]) -> impl Iterator<Item = &'a Starter> {
    let starters = starters.value.iter().flatten();
    starters.filter(|starter| rules.iter().all(|rule| rule.name != starter.name))
}

fn from_starter(starter: &Starter) -> Rule {
    Rule { name: starter.name.clone(), ..starter.rule.clone() }
}

/// Saves `rule`. A new one would replace the tracks of a playlist with its name: asks first.
fn save(ui: &mut Ui<'_>, shared: &mut Shared, rule: &Rule, is_new: bool) {
    let name = rule.name.trim();
    let same = |playlist: &str| playlist.to_lowercase() == name.to_lowercase();
    if !is_new || !shared.known_playlists().iter().any(|playlist| same(&playlist.name)) {
        shared.save_smart(ui, rule);
        return;
    }
    let rule = rule.clone();
    let text = "A playlist of this name is there already. Its songs are replaced by what the rule finds, \
                now and each time it is rebuilt. The playlist's “More” menu can undo it.";
    shared.ask(ui, format!("Replace {name}?"), text, "Replace", move |gui, ui| {
        gui.shared.save_smart(ui, &rule);
    });
}
