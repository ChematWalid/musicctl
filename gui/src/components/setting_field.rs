//! A setting with its label, a fitting widget and what belongs to it.

use std::collections::HashMap;

use cpui::{Field, IconName, Key, Ui};
use serde_json::Value;

use crate::state::config::{Drafts, Numbers};
use crate::state::options::{Kind, PathKind, Setting, pairs};
use crate::state::problem::Action;
use crate::state::remedy::remedy;
use crate::theme::{grown, size, space};

#[derive(Clone, Debug, PartialEq)]
pub enum SettingEvent {
    /// Save this; null and an empty text go back to the default.
    Set(Value),
    /// Let the user choose a file or a folder for it.
    Choose,
    Act(Action),
}

pub fn setting_field(ui: &mut Ui<'_>, setting: &Setting, drafts: &mut Drafts) -> Option<SettingEvent> {
    let event = match setting.kind {
        Kind::Switch => switch(ui, setting),
        Kind::Choice => choice(ui, setting),
        Kind::Number => number(ui, setting, &mut drafts.numbers),
        Kind::Lines if !setting.choices.is_empty() => several(ui, setting),
        Kind::Text | Kind::Lines => typed(ui, setting, &mut drafts.texts),
        Kind::Unknown => shown(ui, setting),
    };
    let button = match setting.action {
        Action::Undo => "Undo the last change of a playlist",
        Action::PreviewSync | Action::PruneOrphans => "Show what a sync would change",
        Action::MoveLibrary => "Move the library…",
        Action::EarlierDays if setting.value == "delete" => "Include the days that are there",
        other => match remedy(other) {
            Some((name, _)) => name,
            None => return event,
        },
    };
    let named = format!("{button}: {}", setting.label);
    let clicked = ui.button(button).outline().small().aria_label(named).clicked();
    clicked.then_some(SettingEvent::Act(setting.action)).or(event)
}

fn switch(ui: &mut Ui<'_>, setting: &Setting) -> Option<SettingEvent> {
    let mut on = setting.value == true;
    let changed = ui.switch(&mut on, &setting.label).changed();
    if !setting.help.is_empty() {
        ui.text(&setting.help).muted().text_sm().w_fill();
    }
    changed.then(|| SettingEvent::Set(on.into()))
}

/// As many letters of a choice are seen in a field that is not as wide as the form.
const LETTERS: usize = 28;
/// Among more choices than this somebody wants to search.
const MANY: usize = 15;

fn choice(ui: &mut Ui<'_>, setting: &Setting) -> Option<SettingEvent> {
    labelled(ui, setting).children(|ui| {
        let long = setting.offered().iter().any(|it| it.words().chars().count() > LETTERS);
        let width = grown(&ui.theme(), size::INPUT_CHOICE);
        let place = ui.column().w_fill().when(!long, |place| place.max_w(width));
        place.children(|ui| choose(ui, setting)).map(SettingEvent::Set)
    })
}

/// The list of a setting alone, as wide as its place: with a field for words where there are many choices.
pub fn choose(ui: &mut Ui<'_>, setting: &Setting) -> Option<Value> {
    let mut chosen = setting.value.as_str().unwrap_or_default().to_owned();
    let mut items = pairs(setting.offered());
    if !items.iter().any(|(value, _)| *value == chosen) {
        items.push((chosen.clone(), chosen.clone()));
    }
    let off = unusable(setting);
    let mut created = None;
    let changed = if setting.others || items.len() > MANY {
        let field = ui.combobox(&mut chosen, &items).disabled_options(&off);
        let field = field.when(setting.others, |field| field.creatable(&mut created));
        field.aria_label(&setting.label).w_fill().changed()
    } else {
        let field = ui.select(&mut chosen, &items).disabled_options(&off);
        field.aria_label(&setting.label).w_fill().changed()
    };
    created.take().or_else(|| changed.then_some(chosen)).map(Value::from)
}

/// Several known names, in the order in which they are chosen. One that cannot be used now says so, and still goes in
/// and out: it is what counts once it can.
fn several(ui: &mut Ui<'_>, setting: &Setting) -> Option<SettingEvent> {
    let mut chosen = texts(&setting.value);
    let mut items = pairs(setting.offered());
    for value in &chosen {
        if !items.iter().any(|(known, _)| known == value) {
            items.push((value.clone(), value.clone()));
        }
    }
    let mut created = None;
    labelled(ui, setting).children(|ui| {
        let field = ui.multi_combobox(&mut chosen, &items);
        let field = field.when(setting.others, |field| field.creatable(&mut created));
        let changed = field.aria_label(&setting.label).w_fill().changed();
        let new = created.take();
        let changed = changed || new.is_some();
        chosen.extend(new);
        changed.then(|| SettingEvent::Set(chosen.into()))
    })
}

fn unusable(setting: &Setting) -> Vec<String> {
    setting.choices.iter().filter(|it| !it.usable).map(|it| it.value.clone()).collect()
}

/// It is kept in `numbers`, which are saved once nobody types there any more.
fn number(ui: &mut Ui<'_>, setting: &Setting, numbers: &mut Numbers) -> Option<SettingEvent> {
    let least = setting.min.unwrap_or(0);
    let range = least..=setting.max.unwrap_or(i64::from(i32::MAX));
    let mut event = None;
    labelled(ui, setting).children(|ui| {
        let mut own = !setting.value.is_null();
        if setting.can_be_empty() && ui.checkbox(&mut own, "Choose it yourself").changed() {
            numbers.forget(&setting.key);
            event = Some(SettingEvent::Set(if own { least.into() } else { Value::Null }));
        }
        if let Some(saved) = setting.value.as_i64() {
            let mut number = numbers.get(&setting.key).unwrap_or(saved);
            let width = grown(&ui.theme(), size::INPUT_NUMBER);
            let input = ui.number_input(&mut number, range).aria_label(&setting.label);
            let input = input.w(width).response();
            if input.changed() {
                let by_button = ui.input().text.is_empty() && ui.input().keys.is_empty();
                numbers.change(&setting.key, number, by_button);
            }
            if input.submitted() || (input.focused() && ui.input().keys.contains(&Key::Tab)) {
                numbers.finish(&setting.key);
            } else if input.focused() {
                numbers.is_typed(&setting.key);
            }
        }
    });
    event
}

/// Text in one line, or a list with one text in each line. It is kept in `drafts` until it is saved.
fn typed(ui: &mut Ui<'_>, setting: &Setting, drafts: &mut HashMap<String, String>) -> Option<SettingEvent> {
    let (label, lines) = (&setting.label, setting.kind == Kind::Lines);
    let saved = match &setting.value {
        Value::Array(_) => texts(&setting.value).join("\n"),
        value => value.as_str().unwrap_or_default().to_owned(),
    };
    let mut text = drafts.get(&setting.key).unwrap_or(&saved).clone();
    let (mut save, mut choose) = (false, false);
    labelled(ui, setting).children(|ui| {
        ui.row().w_fill().gap(space::SMALL).items_end().children(|ui| {
            let input = if lines { ui.textarea(&mut text).multiline(3) } else { ui.text_input(&mut text) };
            save = input.placeholder(setting.hint()).aria_label(label).w_fill().submitted() && !lines;
            if setting.path != PathKind::Nothing {
                let button = ui.button("Choose…").icon(IconName::Folder).outline();
                choose = button.aria_label(format_args!("Choose {label}")).clicked();
            }
            if text != saved {
                save |= ui.button("Save").primary().aria_label(format_args!("Save {label}")).clicked();
            }
        });
    });
    if choose {
        return Some(SettingEvent::Choose);
    }
    if text == saved {
        drafts.remove(&setting.key);
        return None;
    }
    drafts.insert(setting.key.clone(), text.clone());
    save.then(|| SettingEvent::Set(if lines { list(&text) } else { text.trim().into() }))
}

/// One that this window cannot change, with its value.
fn shown(ui: &mut Ui<'_>, setting: &Setting) -> Option<SettingEvent> {
    labelled(ui, setting).children(|ui| drop(ui.text(&setting.value).selectable()));
    None
}

fn list(text: &str) -> Value {
    text.lines().map(str::trim).filter(|line| !line.is_empty()).collect()
}

fn texts(value: &Value) -> Vec<String> {
    value.as_array().into_iter().flatten().filter_map(Value::as_str).map(str::to_owned).collect()
}

/// With its help, unless that is empty: it would leave a gap.
fn labelled<'r, 'a>(ui: &'r mut Ui<'a>, setting: &'r Setting) -> Field<'r, 'a> {
    ui.field(&setting.label).when(!setting.help.is_empty(), |field| field.description(&setting.help))
}
