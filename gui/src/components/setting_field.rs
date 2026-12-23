//! A key of the config file with a label and a fitting widget.

use cpui::{Field, Ui};
use serde_json::Value;

use crate::platform::offer::is_offered;
use crate::state::config::Drafts;
use crate::theme::{size, space};

pub enum Kind {
    /// What it is when the config does not say.
    Switch(bool),
    Choice(&'static [(&'static str, &'static str)]),
    Number(i64),
    Text(&'static str),
    /// One per line.
    Lines(&'static str),
}

pub struct Setting {
    pub key: &'static str,
    pub label: &'static str,
    pub help: &'static str,
    pub kind: Kind,
    /// What the user is told before it is switched on; empty when that destroys nothing.
    pub danger: &'static str,
}

/// A widget for `setting`; returns the new value when it is to be saved.
pub fn setting_field(
    ui: &mut Ui<'_>,
    setting: &Setting,
    value: &Value,
    drafts: &mut Drafts,
) -> Option<Value> {
    match setting.kind {
        Kind::Switch(default) => switch(ui, setting, value.as_bool().unwrap_or(default)),
        Kind::Choice(choices) => choice(ui, setting, value, choices),
        Kind::Number(default) => number(ui, setting, value.as_i64().unwrap_or(default)),
        Kind::Text(hint) => typed(ui, setting, value, drafts, (hint, false)),
        Kind::Lines(hint) => typed(ui, setting, value, drafts, (hint, true)),
    }
}

fn switch(ui: &mut Ui<'_>, setting: &Setting, mut on: bool) -> Option<Value> {
    let changed = ui.switch(&mut on, setting.label).changed();
    if !setting.help.is_empty() {
        ui.text(setting.help).muted().text_sm().w_fill();
    }
    changed.then(|| on.into())
}

fn choice(
    ui: &mut Ui<'_>,
    setting: &Setting,
    value: &Value,
    choices: &[(&'static str, &'static str)],
) -> Option<Value> {
    labelled(ui, setting).children(|ui| {
        let offered = choices.iter().filter(|(v, _)| is_offered(v));
        let mut items: Vec<_> = offered.map(|(v, text)| (v.to_string(), text.to_string())).collect();
        let mut chosen = value.as_str().map_or_else(|| items[0].0.clone(), str::to_owned);
        if !items.iter().any(|(v, _)| *v == chosen) {
            items.push((chosen.clone(), chosen.clone())); // of a plugin
        }
        ui.select(&mut chosen, &items)
            .aria_label(setting.label)
            .w(size::INPUT_CHOICE)
            .changed()
            .then(|| chosen.into())
    })
}

fn number(ui: &mut Ui<'_>, setting: &Setting, mut number: i64) -> Option<Value> {
    labelled(ui, setting).children(|ui| {
        let input = ui.number_input(&mut number, 1..=100).aria_label(setting.label);
        input.w(size::INPUT_NUMBER).changed().then(|| number.into())
    })
}

/// Text with a `hint`, in one line or in several `lines`. It is kept in `drafts` until it is saved.
fn typed(
    ui: &mut Ui<'_>,
    setting: &Setting,
    value: &Value,
    drafts: &mut Drafts,
    (hint, lines): (&str, bool),
) -> Option<Value> {
    let label = setting.label;
    labelled(ui, setting).children(|ui| {
        let saved = match value {
            Value::Array(items) => items.iter().filter_map(Value::as_str).collect::<Vec<_>>().join("\n"),
            value => value.as_str().unwrap_or_default().to_owned(),
        };
        let mut text = drafts.get(setting.key).unwrap_or(&saved).clone();
        let mut save = false;
        ui.row().w_fill().gap(space::SMALL).items_end().children(|ui| {
            let input = if lines { ui.textarea(&mut text).multiline(3) } else { ui.text_input(&mut text) };
            save = input.placeholder(hint).aria_label(label).w_fill().submitted() && !lines;
            if text != saved {
                save |= ui.button("Save").primary().aria_label(format_args!("Save {label}")).clicked();
            }
        });
        if text == saved {
            drafts.remove(setting.key);
            return None;
        }
        drafts.insert(setting.key, text.clone());
        save.then(|| match lines {
            true => text.lines().map(str::trim).filter(|line| !line.is_empty()).collect(),
            false => text.trim().into(),
        })
    })
}

fn labelled<'r, 'a>(ui: &'r mut Ui<'a>, setting: &Setting) -> Field<'r, 'a> {
    // An empty description would leave a gap.
    ui.field(setting.label).when(!setting.help.is_empty(), |f| f.description(setting.help))
}
