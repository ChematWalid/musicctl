//! How the GUI looks: the themes, light or dark, and the accent.

use cpui::Ui;
use serde_json::Value;

use crate::components::colour_field::colour_field;
use crate::components::loaded::loaded;
use crate::components::notice_line::notice_line;
use crate::components::problem::problem_with_help;
use crate::components::section::section;
use crate::components::setting_field::{SettingEvent, setting_field};
use crate::components::theme_card::{ThemeCard, ThemeEvent};
use crate::components::theme_editor::{HeadEvent, ThemeFields, editor_head};
use crate::look::{COVER, OF_THEME, Side};
use crate::state::config::Drafts;
use crate::state::model::Model;
use crate::state::problem::Problem;
use crate::state::themes::{Listing, Theme};
use crate::theme::{self, grown, size, space};

const BRIGHTNESS: &str = "gui.brightness";
const ACCENT: &str = "gui.accent";

pub fn show(ui: &mut Ui<'_>, model: &mut Model) {
    let slot = std::mem::take(&mut model.themes.list);
    loaded(ui, &slot, |ui, list| {
        if model.themes.editing && model.window.state.theme_draft.is_some() {
            editor(ui, model, list);
        } else {
            draft_left(ui, model);
            themes(ui, model, list);
            around_the_theme(ui, model);
        }
    });
    model.themes.list = slot;
}

fn side(ui: &Ui<'_>) -> Side {
    if ui.theme().is_dark() { Side::Dark } else { Side::Light }
}

/// A theme that was begun and not saved.
fn draft_left(ui: &mut Ui<'_>, model: &mut Model) {
    let Some(draft) = &model.window.state.theme_draft else { return };
    let text = format!("Your theme “{}” is not saved yet.", draft.name);
    ui.key("draft", |ui| {
        if notice_line(ui, &text, "Go on", "Go on with your theme") {
            model.themes.editing = true;
        }
        if ui.button("Throw it away").outline().small().clicked() {
            model.discard_draft();
        }
    });
}

fn themes(ui: &mut Ui<'_>, model: &mut Model, list: &Listing) {
    let (on, side) = (model.window.state.look.theme.clone(), side(ui));
    let locked = model.shared.editing;
    let mut asked = None;
    section(ui, "Theme", "A click turns it on. Copy one to make your own.", |ui| {
        let least = grown(&ui.theme(), size::THEME_CARD);
        ui.grid(least).w_fill().gap(space::MEDIUM).children(|ui| {
            for theme in list.themes.iter().filter(|theme| theme.problem.is_empty()) {
                let card = ThemeCard { theme, side, on: theme.name == on, locked };
                let event = ui.key(&theme.name, |ui| card.show(ui));
                asked = event.map(|event| (theme, event)).or(asked.take());
            }
        });
        for theme in list.themes.iter().filter(|theme| !theme.problem.is_empty()) {
            let folder = list.folder.clone();
            let why = Problem { text: theme.problem.clone(), folder, ..Problem::default() };
            ui.key(&theme.name, |ui| problem_with_help(ui, &why));
        }
        if ui.button("Import…").outline().disabled(locked).tooltip("Take a theme from a file").clicked() {
            model.shared.choose_theme_file(ui);
        }
    });
    if let Some((theme, event)) = asked {
        follow(ui, model, theme, event);
    }
}

fn follow(ui: &mut Ui<'_>, model: &mut Model, theme: &Theme, event: ThemeEvent) {
    let name = theme.name.clone();
    match event {
        ThemeEvent::Use => model.use_theme(ui, theme),
        ThemeEvent::Edit => model.edit_theme(ui, theme, true),
        ThemeEvent::Copy => model.edit_theme(ui, theme, false),
        ThemeEvent::Rename => model.shared.rename_theme(ui, name),
        ThemeEvent::Export => model.shared.export_theme(ui, name),
        ThemeEvent::Delete => model.shared.delete_theme(ui, &name),
    }
}

/// Light or dark, and the accent, which stay when another theme is turned on.
fn around_the_theme(ui: &mut Ui<'_>, model: &mut Model) {
    let find = |key: &str| model.shared.options.value.as_ref()?.get(key).cloned();
    let (Some(brightness), Some(accent)) = (find(BRIGHTNESS), find(ACCENT)) else { return };
    ui.column().w_fill().max_w(size::FORM).gap(space::LARGE).children(|ui| {
        ui.heading("With every theme");
        if let Some(SettingEvent::Set(value)) = setting_field(ui, &brightness, &mut Drafts::default()) {
            model.window.state.look.brightness = serde_json::from_value(value.clone()).unwrap_or_default();
            model.shared.save_setting(ui, &brightness, &value);
        }
        let field = ui.field(&accent.label).description(&accent.help);
        let chosen = field.children(|ui| accent_choice(ui, &accent.label, &model.window.state.look.accent));
        if let Some(chosen) = chosen {
            model.window.state.look.accent = chosen;
            model.themes.accent_waits = true;
        }
        if model.themes.accent_waits && !ui.input().down {
            model.themes.accent_waits = false;
            let value = Value::from(model.window.state.look.accent.clone());
            model.shared.save_setting(ui, &accent, &value);
        }
    });
}

/// Returns another accent while somebody chooses it.
fn accent_choice(ui: &mut Ui<'_>, label: &str, value: &str) -> Option<String> {
    let mut kind = if theme::colour(value).is_some() { "" } else { value };
    let choices = [(OF_THEME, "As the theme says"), (COVER, "Of the cover"), ("", "Always the same")];
    let width = grown(&ui.theme(), size::INPUT_CHOICE);
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        let source = ui.select(&mut kind, &choices).aria_label(label).w(width);
        if source.changed() {
            let seen = theme::written(ui.theme().accent);
            return Some(if kind.is_empty() { seen } else { kind.to_owned() });
        }
        if kind.is_empty() { colour_field(ui, "The accent for every theme", value) } else { None }
    })
}

fn editor(ui: &mut Ui<'_>, model: &mut Model, list: &Listing) {
    let mut seen = model.themes.side.unwrap_or(side(ui));
    let (ready, before) = (!model.shared.editing, seen);
    let Some(draft) = &mut model.window.state.theme_draft else { return };
    let event = editor_head(ui, draft, &model.themes.checked, &mut seen, ready);
    if seen != before {
        model.themes.side = Some(seen);
    }
    let fields = ThemeFields {
        fields: &list.fields,
        values: &draft.values,
        origin: &draft.origin,
        unreadable: &model.themes.checked.unreadable,
        side: seen,
    };
    if let Some((key, value)) = fields.show(ui) {
        draft.values.insert(key, value);
        ui.request_repaint();
    }
    match event {
        Some(HeadEvent::Save) => model.save_draft(ui),
        Some(HeadEvent::SaveAs) => draft.become_new(list),
        Some(HeadEvent::Close) => model.close_editor(),
        Some(HeadEvent::Correct) => model.make_readable(ui),
        None => {}
    }
}
