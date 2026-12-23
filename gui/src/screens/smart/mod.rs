//! Playlists that musicctl fills by rules: the list of them, and the editor of one.

mod editor;

use cpui::{IconName, Ui};

use self::editor::{EditorEvent, editor};
use crate::components::empty::empty_with;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::option_row::option_row;
use crate::components::smart_rule_card::{RuleEvent, smart_rule_card};
use crate::components::smart_rule_form::{DELETE, delete_form};
use crate::state::covers::Art;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::state::smart::{self, REBUILD_ALL, Rule, Starter, rebuild_title};
use crate::theme::{size, space};

#[derive(Default)]
pub struct Smart {
    /// The rule that the dialog is about, and whether its playlist goes too.
    doomed: Rule,
    with_playlist: bool,
}

impl Smart {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, data: &mut smart::Smart) {
        data.read(ui, shared);
        if let Some(draft) = &mut data.draft {
            let rules = data.rules.value.as_deref().unwrap_or_default();
            match ui.key("editor", |ui| editor(ui, shared, draft, rules)) {
                Some(EditorEvent::Close) => data.draft = None,
                Some(EditorEvent::Save) => save(ui, shared, &draft.rule, draft.is_new),
                None => {}
            }
            return;
        }
        data.read_starters(ui, shared);
        header(ui, "Smart playlists", "They fill themselves by your rules, e.g. “played most this month”.");
        let rules = data.rules.value.as_deref().unwrap_or_default();
        let mut begin = if rules.is_empty() { None } else { toolbar(ui, shared, rules, &data.starters) };
        let mut chosen = None;
        ui.scroll().fill().gap(space::SMALL).children(|ui| {
            loaded(ui, &data.rules, |ui, rules| {
                chosen = cards(ui, shared, rules);
                if rules.is_empty() {
                    begin = suggestions(ui, &data.starters);
                }
            });
        });
        if let Some((rule, event)) = chosen {
            self.on_rule(ui, shared, data, rule, event);
        }
        if let Some(rule) = begin {
            data.write(rule, true);
        }
        if delete_form(ui, &self.doomed.name, self.doomed.tracks.is_some(), &mut self.with_playlist) {
            shared.delete_smart(ui, &self.doomed.name, self.with_playlist);
        }
    }

    fn on_rule(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        data: &mut smart::Smart,
        rule: Rule,
        event: RuleEvent,
    ) {
        match event {
            RuleEvent::Open => shared.open_smart(ui, &rule),
            RuleEvent::Rebuild => shared.rebuild_smart(ui, rule.name),
            RuleEvent::Edit => data.write(rule, false),
            RuleEvent::Delete => {
                (self.doomed, self.with_playlist) = (rule, false);
                ui.open_dialog(DELETE);
            }
        }
    }
}

/// The buttons above the `rules`. Returns the rule to begin with.
fn toolbar(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    rules: &[Rule],
    starters: &Loaded<Vec<Starter>>,
) -> Option<Rule> {
    let mut begin = None;
    ui.flow().w_fill().gap(space::SMALL).children(|ui| {
        let new = ui.button("New smart playlist").icon(IconName::Plus).primary().response();
        ui.dropdown_menu(&new).children(|ui| {
            if ui.menu_item("From scratch").clicked() {
                begin = Some(Rule::default());
            }
            ui.separator();
            for starter in unused(starters, rules) {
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
    begin
}

/// Every rule, and what was chosen for one of them.
fn cards(ui: &mut Ui<'_>, shared: &mut Shared, rules: &[Rule]) -> Option<(Rule, RuleEvent)> {
    let mut chosen = None;
    for rule in rules {
        let busy = shared.jobs.runs(&rebuild_title(&rule.name)) || shared.jobs.runs(REBUILD_ALL);
        let playlists = shared.playlists.value.iter().flatten();
        let filled = playlists.into_iter().find(|playlist| playlist.rule.as_ref() == Some(&rule.name));
        // What is not built yet has no covers.
        let art = match filled {
            Some(playlist) => shared.covers.playlist(ui, &playlist.front, size::COVER_ROW),
            None => Art::None,
        };
        if let Some(event) = ui.key(&rule.name, |ui| smart_rule_card(ui, rule, &art, busy)) {
            chosen = Some((rule.clone(), event));
        }
    }
    chosen
}

/// What to begin with where there is no rule yet.
fn suggestions(ui: &mut Ui<'_>, starters: &Loaded<Vec<Starter>>) -> Option<Rule> {
    let mut begin = None;
    let about = "Begin with one of these, or from scratch. You can change everything.";
    empty_with(ui, IconName::Star, "No smart playlists yet", about, |ui| {
        loaded(ui, starters, |ui, starters| {
            for starter in starters {
                if ui.key(&starter.name, |ui| starter_card(ui, &starter.name, &starter.about)) {
                    begin = Some(from_starter(starter));
                }
            }
        });
        if starter_card(ui, "From scratch", "Choose everything yourself.") {
            begin = Some(Rule::default());
        }
    });
    begin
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
    shared.ask(ui, format!("Replace {name}?"), text, "Replace", move |model, ui| {
        model.shared.save_smart(ui, &rule);
    });
}
