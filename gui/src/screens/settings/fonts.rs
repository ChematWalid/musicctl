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

/// The keys of the settings, and what each is called in what Tarab says about the fonts.
pub const EACH: [(&str, &str); 2] = [("gui.font", TEXTS), ("gui.title_font", TITLES)];

pub fn show(ui: &mut Ui<'_>, model: &mut Model) {
    let find = |(key, name)| Some((model.shared.options.value.as_ref()?.get(key)?.clone(), name));
    let settings: Vec<(Setting, &str)> = EACH.into_iter().filter_map(find).collect();
    let keys = EACH.map(|(key, _)| key);
    if sought::is_coming(model, &keys) {
        model.themes.fonts_open = Some(true);
    }
    let has_problem = EACH
        .iter()
        .any(|(_, name)| model.shared.opened.fonts.problem(&model.window.state.fonts, name).is_some());
    let was_open = model.themes.fonts_open.unwrap_or(has_problem);
    let mut open = was_open;
    sought::place(ui, model, &keys, |ui, model| {
        ui.collapsible(title(&settings, open)).open(&mut open).children(|ui| choices(ui, model, &settings));
        if model.font_waits() && restart_line(ui, "The next start has this font.", model.shared.editing) {
            ui.trigger(Command::Restart);
        }
    });
    if open != was_open {
        model.themes.fonts_open = Some(open);
    }
}

/// Closed, it says which fonts are chosen, so that nothing is hidden.
fn title(settings: &[(Setting, &str)], open: bool) -> String {
    let chosen = |wanted: &str| {
        let setting = settings.iter().find(|(_, name)| *name == wanted);
        setting.and_then(|(setting, _)| setting.value.as_str()).unwrap_or_default()
    };
    match (chosen(TEXTS), chosen(TITLES)) {
        _ if open => "Fonts".to_owned(),
        ("", "") => "Fonts: the usual ones".to_owned(),
        (texts, "") => format!("Fonts: {texts}"),
        ("", titles) => format!("Fonts: the usual one, titles {titles}"),
        (texts, titles) => format!("Fonts: {texts}, titles {titles}"),
    }
}

fn choices(ui: &mut Ui<'_>, model: &mut Model, settings: &[(Setting, &str)]) {
    ui.column().w_fill().gap(space::SMALL).children(|ui| {
        ui.flow().w_fill().gap(space::LARGE).children(|ui| {
            for (setting, _) in settings {
                if let Some(value) = ui.key(&setting.key, |ui| font_choice(ui, setting)) {
                    model.shared.save_setting(ui, setting, &value);
                }
            }
        });
        ui.row().w_fill().gap(space::LARGE).children(|ui| {
            for (setting, name) in settings {
                ui.key(&setting.key, |ui| sample(ui, model, setting, name));
            }
        });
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

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    #[test]
    fn a_closed_choice_says_which_fonts_are_chosen() {
        let named = |texts: &str, titles: &str, open| {
            let setting = |value: &str| serde_json::from_value(json!({"value": value})).unwrap();
            title(&[(setting(texts), TEXTS), (setting(titles), TITLES)], open)
        };
        assert_eq!(named("", "", false), "Fonts: the usual ones");
        assert_eq!(named("Noto Serif", "", false), "Fonts: Noto Serif");
        assert_eq!(named("", "Amiri", false), "Fonts: the usual one, titles Amiri");
        assert_eq!(named("Noto Serif", "Amiri", false), "Fonts: Noto Serif, titles Amiri");
        assert_eq!(named("Noto Serif", "Amiri", true), "Fonts");
    }
}
