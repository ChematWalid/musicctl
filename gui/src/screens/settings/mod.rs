//! The settings and logins: the groups that `tarab config options` tells, with one of them open.

pub mod accounts;
mod fonts;
pub mod library;
mod look;
mod options;
mod parts;
mod phone;
mod sought;
mod updates;

use cpui::{Time, Ui};

use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::problem::problem;
use crate::components::setting_groups::{SearchKey, group_choice, group_list, has_room, setting_search};
use crate::components::setting_results::setting_results;
use crate::state::model::Model;
use crate::state::options::Options;
use crate::state::setting_groups::{Group, Shown};
use crate::theme::{grown, size, space};

/// The group with this one has a page of its own, with a card for each theme.
const THEME: &str = "gui.theme";

#[derive(Default)]
pub struct Settings {
    /// The time of day for new recommendations, typed but not saved.
    time: Option<Time>,
}

impl Settings {
    /// `width` is that of the page.
    pub fn show(&mut self, ui: &mut Ui<'_>, model: &mut Model, width: f32) {
        header(
            ui,
            model.shared.here.back.as_deref(),
            "Settings",
            "Changes are saved at once. What has a button “Save” waits for it.",
        );
        loaded(ui, &model.shared.options, |_, _| {});
        let Some(options) = &model.shared.options.value else { return };
        open_sought(&mut model.settings.shown, options);
        let names: Vec<_> = options.groups.iter().map(|group| group.name.clone()).collect();
        let list = grown(&ui.theme(), size::SETTING_GROUPS);
        if has_room(ui, width) {
            ui.row().fill().gap(space::PAGE).children(|ui| {
                let side = ui.column().w(list).h_fill().gap(space::SMALL);
                let key = side.children(|ui| {
                    let key = setting_search(ui, &mut model.settings.shown.words);
                    ui.scroll().fill().gap(space::HAIR).children(|ui| choose(ui, model, &names, group_list));
                    key
                });
                ui.column().fill().children(|ui| self.page(ui, model, key));
            });
        } else {
            let key = ui.row().w_fill().gap(space::SMALL).children(|ui| {
                choose(ui, model, &names, group_choice);
                setting_search(ui, &mut model.settings.shown.words)
            });
            self.page(ui, model, key);
        }
    }

    /// What is found, or the group that is open.
    fn page(&mut self, ui: &mut Ui<'_>, model: &mut Model, key: Option<SearchKey>) {
        let Some(options) = &model.shared.options.value else { return };
        let Shown { group, words, .. } = &model.settings.shown;
        if !words.trim().is_empty() {
            let found = options.found(words);
            let scroll = ui.scroll().fill().gap(space::SMALL);
            let chosen =
                scroll.children(|ui| setting_results(ui, &found, words, key == Some(SearchKey::Enter)));
            let best = found.first().filter(|_| key == Some(SearchKey::Show));
            if let Some(it) = chosen.or(best) {
                model.show_setting(&it.item);
            }
            return;
        }
        let Some(group) = options.groups.iter().find(|it| it.name == *group).cloned() else { return };
        ui.key(&group.name, |ui| {
            if group.has(THEME) {
                ui.column().fill().gap(space::MEDIUM).children(|ui| {
                    wrong_elsewhere(ui, model, &group);
                    look::show(ui, model);
                });
                return;
            }
            let ((), area) = ui.scroll().fill().gap(space::LARGE).children_with_response(|ui| {
                wrong_elsewhere(ui, model, &group);
                options::show(ui, model, &mut self.time, &group);
            });
            model.shared.here.scrolled.keep(ui, &area);
        });
    }
}

/// Lets the user choose another group; while something is searched, none is open. That ends a search and what one led to.
fn choose(
    ui: &mut Ui<'_>,
    model: &mut Model,
    names: &[String],
    draw: fn(&mut Ui<'_>, &[String], &mut String),
) {
    let shown = &mut model.settings.shown;
    let before = if shown.words.trim().is_empty() { shown.group.clone() } else { String::new() };
    let mut open = before.clone();
    draw(ui, names, &mut open);
    if open != before {
        shown.group = open;
        shown.words.clear();
        shown.sought = None;
    }
}

/// Opens the group of what something led to, and the first one at the start.
fn open_sought(shown: &mut Shown, options: &Options) {
    let sought = shown.sought.as_ref().filter(|sought| !sought.is_seen);
    if let Some(group) = sought.and_then(|sought| options.group_with(&sought.item)) {
        shown.group.clone_from(&group.name);
    }
    if !options.groups.iter().any(|group| group.name == shown.group) {
        shown.group = options.groups.first().map(|group| group.name.clone()).unwrap_or_default();
    }
}

/// Says what is wrong with a setting that `group` has no field for now.
fn wrong_elsewhere(ui: &mut Ui<'_>, model: &Model, group: &Group) {
    let Some(wrong) = &model.settings.drafts.wrong else { return };
    let key = &wrong.why.setting;
    let options = model.shared.options.value.as_ref();
    let has_field = options.is_some_and(|options| options.wanted(key).is_some());
    if !has_field || !group.has(key) || group.has(THEME) {
        problem(ui, &wrong.why.text);
    }
}
