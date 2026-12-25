//! The fonts: a choice for all texts and one for titles, how each looks, and the start that they need.

use cpui::Ui;

use super::sought;
use crate::components::font_choice::{FontSample, font_choice};
use crate::components::restart_line::restart_line;
use crate::fonts::{TEXTS, TITLES};
use crate::nav::Command;
use crate::state::model::Model;
use crate::state::options::Setting;
use crate::theme::space;

/// The keys of the settings, and what each is called in what musicctl says about the fonts.
pub const EACH: [(&str, &str); 2] = [("gui.font", TEXTS), ("gui.title_font", TITLES)];

pub fn show(ui: &mut Ui<'_>, model: &mut Model) {
    let find = |(key, name)| Some((model.shared.options.value.as_ref()?.get(key)?.clone(), name));
    let settings: Vec<(Setting, &str)> = EACH.into_iter().filter_map(find).collect();
    sought::place(ui, model, &EACH.map(|(key, _)| key), |ui, model| {
        ui.flow().w_fill().gap(space::LARGE).children(|ui| {
            for (setting, _) in &settings {
                if let Some(value) = ui.key(&setting.key, |ui| font_choice(ui, setting)) {
                    model.shared.save_setting(ui, setting, &value);
                }
            }
        });
        ui.row().w_fill().gap(space::LARGE).children(|ui| {
            for (setting, name) in &settings {
                ui.key(&setting.key, |ui| sample(ui, model, setting, name));
            }
        });
        if model.font_waits() && restart_line(ui, "The next start has this font.", model.shared.editing) {
            ui.trigger(Command::Restart);
        }
    });
}

/// Of the usual font there is nothing to show: every page has it, or will have.
fn sample(ui: &mut Ui<'_>, model: &mut Model, setting: &Setting, name: &str) {
    let chosen = setting.value.as_str().unwrap_or_default();
    if chosen.is_empty() {
        return;
    }
    let sample = model.themes.samples.get(ui, &model.shared, name, chosen).as_ref();
    let problem = model.shared.opened.fonts.problem(&model.window.state.fonts, name);
    FontSample { setting, sample, problem }.show(ui);
}
