//! Pieces that several screens use.

use cpui::{IconName, TableColumn, Ui};
use serde_json::Value;

use crate::shared::Loaded;

/// Longest list shown in full; the rest is counted.
const LIST_LIMIT: usize = 200;

/// A screen's title, with what it is for.
pub fn header(ui: &mut Ui<'_>, title: &str, about: &str) {
    ui.column().w_fill().gap(4).children(|ui| {
        ui.title(title);
        ui.text(about).muted().w_fill();
    });
}

/// An error or warning of musicctl. One with several lines may point at a column with a caret.
pub fn problem(ui: &mut Ui<'_>, text: &str) {
    if !text.contains('\n') {
        let alert = ui.alert(text).danger();
        if text.contains("`musicctl auth ") {
            alert.title("Log in under Settings, Accounts");
        }
        return;
    }
    let danger = ui.theme().danger;
    ui.row().w_fill().p(12).gap(12).rounded_md().border(1, danger).children(|ui| {
        ui.icon(IconName::Error).text_color(danger);
        ui.scroll().both_axes().w_fill().max_h(160).children(|ui| {
            for line in text.lines() {
                ui.text(if line.is_empty() { " " } else { line }).mono().selectable();
            }
        });
    });
}

/// Shows `slot`: what was read, or that it is loading, or why it failed.
pub fn loaded<T>(ui: &mut Ui<'_>, slot: &Loaded<T>, show: impl FnOnce(&mut Ui<'_>, &T)) {
    for text in slot.error.iter().chain(&slot.warnings) {
        problem(ui, text);
    }
    if slot.loading {
        ui.row().gap(8).items_center().children(|ui| {
            ui.spinner();
            ui.text("Loading…").muted();
        });
    }
    if let Some(value) = &slot.value {
        show(ui, value);
    }
}

/// Any data of a command, for people.
pub fn facts(ui: &mut Ui<'_>, value: &Value) {
    match value {
        Value::Object(map) => {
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
        Value::Array(items) => {
            ui.column().w_fill().gap(6).children(|ui| {
                for (i, item) in items.iter().take(LIST_LIMIT).enumerate() {
                    // Tracks are named by their label.
                    ui.key(i, |ui| match scalar(item).or_else(|| scalar(&item["label"])) {
                        Some(text) => drop(ui.text(text).w_fill().selectable()),
                        None if item.is_null() => {}
                        None => {
                            ui.column().w_fill().p(12).gap(8).bordered().rounded_md().children(|ui| {
                                facts(ui, item);
                            });
                        }
                    });
                }
                if items.len() > LIST_LIMIT {
                    ui.text(format_args!("and {} more", items.len() - LIST_LIMIT)).muted();
                }
            });
        }
        other => {
            if let Some(text) = scalar(other) {
                ui.text(text).w_fill().selectable();
            }
        }
    }
}

/// A value that fits in a line; `None` for lists, objects and nothing.
pub fn scalar(value: &Value) -> Option<String> {
    match value {
        Value::Bool(yes) => Some(if *yes { "Yes" } else { "No" }.into()),
        Value::Number(n) => Some(n.to_string()),
        Value::String(text) if text.is_empty() => None,
        Value::String(text) => Some(text.clone()),
        _ => None,
    }
}

/// `failed_downloads` as "Failed downloads". Names of playlists and files stay as they are.
pub fn words(key: &str) -> String {
    match key {
        "total_mib" => return "Size in MiB".into(),
        "tracks_dir" => return "Folder".into(),
        "unique_tracks" => return "Tracks".into(),
        "history_source" => return "Plays recorded by".into(),
        "current" => return "Days in a row, now".into(),
        "longest" => return "Most days in a row".into(),
        "longest_from" => return "Most days, from".into(),
        "longest_to" => return "Most days, to".into(),
        _ => {}
    }
    if !key.chars().all(|c| c.is_ascii_lowercase() || c == '_') {
        return key.to_owned();
    }
    let text = key.replace('_', " ");
    let mut chars = text.chars();
    chars.next().map_or(String::new(), |first| first.to_ascii_uppercase().to_string() + chars.as_str())
}

/// A table that only shows `rows`, as tall as they are.
pub fn plain_table(ui: &mut Ui<'_>, columns: &[TableColumn<'_>], rows: &[Vec<String>]) {
    ui.table(columns, rows.len()).show(|row, i| {
        for cell in &rows[i] {
            row.text(cell).truncate();
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keys_become_words() {
        assert_eq!(words("failed_downloads"), "Failed downloads");
        assert_eq!(words("total_mib"), "Size in MiB");
        assert_eq!(words("My_Mix"), "My_Mix");
    }
}
