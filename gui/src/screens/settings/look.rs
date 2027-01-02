//! How the GUI looks: the themes, light or dark, and the accent.

use cpui::{IconName, Ui};
use serde_json::Value;

use super::{THEME, fonts, sought};
use crate::components::colour_field::colour_field;
use crate::components::loaded::loaded;
use crate::components::notice_line::notice_line;
use crate::components::problem::problem_with_help;
use crate::components::theme_card::ThemeEvent;
use crate::components::theme_editor::{HeadEvent, ThemeFields, editor_head};
use crate::components::theme_grid::ThemeGrid;
use crate::look::{COVER, OF_THEME, Side};
use crate::state::model::Model;
use crate::state::options::Setting;
use crate::state::problem::Problem;
use crate::state::themes::{Focus, Kind, Listing, Theme, parts};
use crate::theme::{self, grown, size, space};

const BRIGHTNESS: &str = "gui.brightness";
const ACCENT: &str = "gui.accent";
const FONT: &str = fonts::EACH[0].0;
const TITLE_FONT: &str = fonts::EACH[1].0;
const KEEP_COLOURS: &str = "gui.keep_colours";

/// The head of the editor stays where it is while the fields scroll.
pub fn show(ui: &mut Ui<'_>, model: &mut Model) {
    let slot = std::mem::take(&mut model.themes.list);
    loaded(ui, &slot, |ui, list| {
        if model.themes.editing && model.window.state.theme_draft.is_some() {
            sought::mark(ui, model, &[BRIGHTNESS, ACCENT, FONT, TITLE_FONT, THEME, KEEP_COLOURS]);
            editor(ui, model, list);
            return;
        }
        ui.scroll().fill().gap(space::LARGE).children(|ui| {
            draft_left(ui, model);
            sought::place(ui, model, &[BRIGHTNESS, ACCENT], around_the_theme);
            fonts::show(ui, model);
            themes(ui, model, list);
        });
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
            model.go_on();
        }
        if ui.button("Throw it away").outline().small().clicked() {
            model.discard_draft(ui);
        }
    });
}

fn themes(ui: &mut Ui<'_>, model: &mut Model, list: &Listing) {
    let mut asked = None;
    let focus = model.themes.focus.take_if(|focus| matches!(focus, Focus::Card(_)));
    ui.column().w_fill().pb(space::PAGE).gap(space::MEDIUM).children(|ui| {
        sought::place(ui, model, &[THEME, KEEP_COLOURS], |ui, model| {
            ui.column().w_fill().gap(space::MEDIUM).children(|ui| {
                themes_head(ui, model, list);
                themes_filter(ui, model);
                about_colours(ui, model);
            });
        });
        for theme in list.themes.iter().filter(|theme| !theme.problem.is_empty()) {
            let folder = list.folder.clone();
            let text = format!("The theme “{}” cannot be used: {}.", theme.name, theme.problem);
            let why = Problem { text, folder, ..Problem::default() };
            ui.key(&theme.name, |ui| problem_with_help(ui, &why));
        }
        let side = match model.themes.filter.kind {
            Kind::Light => Side::Light,
            Kind::Dark => Side::Dark,
            _ => side(ui),
        };
        let grid = ThemeGrid {
            themes: &list.themes,
            filter: &model.themes.filter,
            on: &model.window.state.look.theme,
            side,
            locked: model.shared.editing,
            focus: focus
                .as_ref()
                .and_then(|focus| if let Focus::Card(name) = focus { Some(&**name) } else { None }),
        };
        asked = grid.show(ui);
    });
    if let Some((theme, event)) = asked {
        follow(ui, model, theme, event);
    }
}

/// Where the themes begin, and how new ones come.
fn themes_head(ui: &mut Ui<'_>, model: &mut Model, list: &Listing) {
    let locked = model.shared.editing;
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        ui.heading("Themes");
        if ui.button("New theme").icon(IconName::Plus).outline().disabled(locked).clicked()
            && let Some(theme) = list.get(&model.window.state.look.theme).or(list.get(&list.present))
        {
            model.edit_theme(ui, theme, false);
        }
        let import = ui.button("Import…").icon(IconName::Folder).outline().disabled(locked);
        if import.tooltip("Take a theme from a file, or drop the file here").clicked() {
            model.shared.choose_theme_file(ui);
        }
    });
}

/// What is shown of the themes.
fn themes_filter(ui: &mut Ui<'_>, model: &mut Model) {
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        let (filter, width) = (&mut model.themes.filter, grown(&ui.theme(), size::INPUT_SHORT));
        ui.segmented(&mut filter.kind).aria_label("Which themes").children(|group| {
            for (kind, name) in Kind::EACH {
                group.item(kind, name);
            }
        });
        let words = ui.text_input(&mut filter.words).placeholder("Find a theme").aria_label("Find a theme");
        words.w(width);
    });
}

/// Which colours of the theme that is on are drawn as others, and the choice about that.
fn about_colours(ui: &mut Ui<'_>, model: &mut Model) {
    let look = &model.window.state.look;
    let (text, button, keep) = if !look.corrections.is_empty() {
        let parts = parts(&look.corrections);
        let text =
            format!("Drawn a little lighter or darker in {}, so that you can see it: {parts}.", look.theme);
        (text, "Keep my colours", true)
    } else if !look.unreadable.is_empty() {
        (format!("{} keeps its colours, and some are hard to see.", look.theme), "Correct them", false)
    } else {
        return;
    };
    let locked = model.shared.editing;
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        ui.text(&text).muted();
        if ui.button(button).outline().small().disabled(locked).clicked() {
            model.keep_colours(ui, keep);
        }
    });
}

fn follow(ui: &mut Ui<'_>, model: &mut Model, theme: &Theme, event: ThemeEvent) {
    let name = theme.name.clone();
    match event {
        ThemeEvent::Use => model.use_theme(ui, theme),
        ThemeEvent::UseSide(brightness) => model.use_side(ui, theme, brightness),
        ThemeEvent::Edit => model.edit_theme(ui, theme, true),
        ThemeEvent::Copy => model.edit_theme(ui, theme, false),
        ThemeEvent::Rename => model.shared.rename_theme(ui, name),
        ThemeEvent::Export => model.shared.export_theme(ui, name),
        ThemeEvent::Delete => model.shared.delete_theme(ui, &name),
    }
}

/// Light or dark, and the accent, which stay when another theme is turned on. In one line, so that the themes are near.
fn around_the_theme(ui: &mut Ui<'_>, model: &mut Model) {
    let find = |key: &str| model.shared.options.value.as_ref()?.get(key).cloned();
    let (Some(brightness), Some(accent)) = (find(BRIGHTNESS), find(ACCENT)) else { return };
    ui.flow().w_fill().gap(space::LARGE).items_center().children(|ui| {
        let chosen = beside(ui, &brightness.label, |ui| brightness_choice(ui, &brightness, model));
        if let Some(value) = chosen {
            model.window.state.look.brightness = serde_json::from_value(value.clone()).unwrap_or_default();
            model.shared.save_setting(ui, &brightness, &value);
        }
        let chosen =
            beside(ui, &accent.label, |ui| accent_choice(ui, &accent.label, &model.window.state.look.accent));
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

/// `label` with what is chosen beside it.
fn beside<T>(ui: &mut Ui<'_>, label: &str, choice: impl FnOnce(&mut Ui<'_>) -> T) -> T {
    ui.row().gap(space::SMALL).items_center().children(|ui| {
        ui.text(label);
        choice(ui)
    })
}

fn brightness_choice(ui: &mut Ui<'_>, setting: &Setting, model: &Model) -> Option<Value> {
    let mut chosen = model.window.state.look.brightness.word().to_owned();
    let items: Vec<_> = setting.choices.iter().map(|it| (it.value.clone(), it.label.clone())).collect();
    let width = grown(&ui.theme(), size::INPUT_SHORT);
    let select = ui.select(&mut chosen, &items).aria_label(&setting.label).w(width);
    let select = select.tooltip("A theme that is only light or only dark stays so");
    select.changed().then(|| Value::from(chosen))
}

/// Returns another accent while somebody chooses it.
fn accent_choice(ui: &mut Ui<'_>, label: &str, value: &str) -> Option<String> {
    let mut kind = if theme::colour(value).is_some() { "" } else { value };
    let choices = [(OF_THEME, "As the theme says"), (COVER, "Of the cover"), ("", "Always the same")];
    let width = grown(&ui.theme(), size::INPUT_SHORT);
    ui.row().gap(space::SMALL).items_center().children(|ui| {
        let source = ui.select(&mut kind, &choices).aria_label(label).w(width);
        let source = source.tooltip("It is made lighter or darker where it could not be read");
        if source.changed() {
            let seen = theme::written(ui.theme().accent);
            return Some(if kind.is_empty() { seen } else { kind.to_owned() });
        }
        if kind.is_empty() { colour_field(ui, "The accent for every theme", value, &mut false) } else { None }
    })
}

fn editor(ui: &mut Ui<'_>, model: &mut Model, list: &Listing) {
    let mut first = model.themes.focus.take_if(|focus| *focus == Focus::Editor).is_some();
    let ready = !model.shared.editing;
    let Some(draft) = &mut model.window.state.theme_draft else { return };
    let before = draft.only_side().or(model.themes.side).unwrap_or(side(ui));
    let mut seen = before;
    let event = editor_head(ui, draft, &model.themes.checked, &mut seen, (ready, &mut first));
    if seen != before {
        model.themes.side = Some(seen);
    }
    let fields = ThemeFields {
        fields: &list.fields,
        values: &draft.values,
        origin: &draft.origin,
        unreadable: &model.themes.checked.unreadable,
        corrected: model.themes.checked.of(draft, false).filter(|_| !draft.keep),
        side: seen,
    };
    let changed = ui.scroll().fill().children(|ui| fields.show(ui, &mut first));
    if let Some((key, value)) = changed {
        draft.set(key, value, ui.input().down);
        ui.request_repaint();
    }
    match event {
        Some(HeadEvent::Save) => model.save_draft(ui),
        Some(HeadEvent::SaveAs) => draft.become_new(list),
        Some(HeadEvent::Close) => model.close_editor(),
        None => {}
    }
}
