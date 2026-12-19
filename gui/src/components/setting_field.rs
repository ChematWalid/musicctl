//! A key of the config file with a label and a fitting widget.

use std::collections::HashMap;

use cpui::{Field, Ui};
use serde_json::Value;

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
}

/// Text that is typed but not saved, by key.
pub type Drafts = HashMap<&'static str, String>;

/// A widget for `setting`; returns the new value when it is to be saved.
pub fn setting_field(
    ui: &mut Ui<'_>,
    setting: &Setting,
    value: &Value,
    drafts: &mut Drafts,
) -> Option<Value> {
    let label = setting.label;
    match setting.kind {
        Kind::Switch(default) => {
            let mut on = value.as_bool().unwrap_or(default);
            let changed = ui.switch(&mut on, label).changed();
            if !setting.help.is_empty() {
                ui.text(setting.help).muted().text_sm().w_fill();
            }
            changed.then(|| on.into())
        }
        Kind::Choice(choices) => labelled(ui, setting).children(|ui| {
            let mut chosen = value.as_str().unwrap_or(choices[0].0).to_owned();
            let mut items: Vec<_> =
                choices.iter().map(|(v, text)| (v.to_string(), text.to_string())).collect();
            if !choices.iter().any(|(v, _)| *v == chosen) {
                items.push((chosen.clone(), chosen.clone())); // of a plugin
            }
            ui.select(&mut chosen, &items)
                .aria_label(label)
                .w(size::INPUT_CHOICE)
                .changed()
                .then(|| chosen.into())
        }),
        Kind::Number(default) => labelled(ui, setting).children(|ui| {
            let mut number = value.as_i64().unwrap_or(default);
            let changed =
                ui.number_input(&mut number, 1..=100).aria_label(label).w(size::INPUT_NUMBER).changed();
            changed.then(|| number.into())
        }),
        Kind::Text(hint) | Kind::Lines(hint) => labelled(ui, setting).children(|ui| {
            let lines = matches!(setting.kind, Kind::Lines(_));
            let saved = match value {
                Value::Array(items) => items.iter().filter_map(Value::as_str).collect::<Vec<_>>().join("\n"),
                value => value.as_str().unwrap_or_default().to_owned(),
            };
            let mut text = drafts.get(setting.key).unwrap_or(&saved).clone();
            let mut save = false;
            ui.row().w_fill().gap(space::SMALL).items_end().children(|ui| {
                let input =
                    if lines { ui.textarea(&mut text).multiline(3) } else { ui.text_input(&mut text) };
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
        }),
    }
}

fn labelled<'r, 'a>(ui: &'r mut Ui<'a>, setting: &Setting) -> Field<'r, 'a> {
    // An empty description would leave a gap.
    ui.field(setting.label).when(!setting.help.is_empty(), |f| f.description(setting.help))
}
