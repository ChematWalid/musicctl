//! Any data of a command, for people.

use cpui::Ui;
use serde_json::{Map, Value};

use crate::text::{scalar, words};
use crate::theme::space;

/// Longest list shown in full; the rest is counted.
const LIST_LIMIT: usize = 200;

/// Plain values as a list, the others in parts that open and close.
pub fn facts(ui: &mut Ui<'_>, value: &Value) {
    match value {
        Value::Object(map) => object(ui, map),
        Value::Array(items) => {
            ui.column().w_fill().gap(space::SNUG).children(|ui| list(ui, items));
        }
        other => {
            if let Some(text) = scalar(other) {
                ui.text(text).w_fill().selectable();
            }
        }
    }
}

fn object(ui: &mut Ui<'_>, map: &Map<String, Value>) {
    let plain: Vec<_> = map.iter().filter_map(|(k, v)| Some((k, scalar(v)?))).collect();
    if !plain.is_empty() {
        ui.description_list().children(|list| {
            for (key, text) in plain {
                list.key(key, |list| list.item(words(key)).text(text));
            }
        });
    }
    for (key, value) in map {
        let count = match value {
            Value::Array(items) => items.len(),
            Value::Object(items) => items.len(),
            _ => 0,
        };
        if count > 0 {
            ui.key(key, |ui| {
                ui.collapsible(format!("{} ({count})", words(key)))
                    .default_open(count <= 10)
                    .children(|ui| facts(ui, value));
            });
        }
    }
}

/// What an item with several facts is called, so that it can be found and opened.
fn name(item: &Value) -> Option<&str> {
    ["playlist", "name", "title"].iter().find_map(|key| item[*key].as_str()).filter(|name| !name.is_empty())
}

/// Songs are named by their label.
fn list(ui: &mut Ui<'_>, items: &[Value]) {
    for (i, item) in items.iter().take(LIST_LIMIT).enumerate() {
        ui.key(i, |ui| match scalar(item).or_else(|| scalar(&item["label"])) {
            Some(text) => drop(ui.text(text).w_fill().selectable()),
            None if item.is_null() => {}
            None if let Some(name) = name(item) => {
                ui.collapsible(name).children(|ui| facts(ui, item));
            }
            None => {
                ui.column().w_fill().p(space::MEDIUM).gap(space::SMALL).bordered().rounded_md().children(
                    |ui| {
                        facts(ui, item);
                    },
                );
            }
        });
    }
    if items.len() > LIST_LIMIT {
        ui.text(format_args!("and {} more", items.len() - LIST_LIMIT)).muted();
    }
}
