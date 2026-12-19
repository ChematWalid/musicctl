//! The query language: what can be typed, with what it does.

use cpui::Ui;
use serde::Deserialize;
use serde_json::{Map, Value};

/// The steps and fields of `capabilities`.
#[derive(Deserialize)]
pub struct Language {
    stages: Map<String, Value>,
    fields: Map<String, Value>,
}

/// The steps that work in this window, by what they are for, and the fields of filters.
pub fn query_reference(ui: &mut Ui<'_>, language: &Language) {
    for (title, about, kinds) in [
        ("Begin with", "Where the tracks come from.", ["source", "either"].as_slice()),
        (
            "Choose",
            "After “|”. Directly after from, library or history, you can write where, sort by (or order by) and limit \
             without “|”.",
            &["filter"],
        ),
        ("Do something", "After “|”, with the tracks chosen so far.", &["action"]),
    ] {
        let stages = language.stages.values().filter(|stage| kinds.iter().any(|kind| stage["kind"] == *kind));
        section(ui, title, about, stages.filter_map(|stage| Some((usage(stage)?, stage))));
    }
    let about = "In filters: genre:rap, plays>3, title~^Love; combined with AND, OR, NOT and parentheses.";
    section(ui, "Fields", about, language.fields.iter().map(|(name, field)| (name.clone(), field)));
}

/// How to write a step; `None` if it needs a terminal.
fn usage(stage: &Value) -> Option<String> {
    let usage = stage["usage"].as_str()?;
    if stage["refused"] != true {
        return Some(usage.to_owned());
    }
    // In the background it needs none.
    usage.contains("[--background]").then(|| usage.replace("[--background]", "--background"))
}

fn section<'a>(
    ui: &mut Ui<'_>,
    title: &str,
    about: &str,
    entries: impl Iterator<Item = (String, &'a Value)>,
) {
    ui.heading(title);
    ui.text(about).muted().w_fill();
    ui.key(title, |ui| {
        ui.description_list().children(|list| {
            for (name, entry) in entries {
                let help = entry["help"].as_str().unwrap_or_default();
                list.key(&name, |list| list.item(&name).text(help));
            }
        });
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn steps_for_a_terminal_are_left_out() {
        assert_eq!(usage(&json!({"usage": "browse", "refused": true})), None);
        let play = json!({"usage": "play [--player PLAYER] [--background]", "refused": true});
        assert_eq!(usage(&play).as_deref(), Some("play [--player PLAYER] --background"));
        assert_eq!(usage(&json!({"usage": "library", "refused": false})).as_deref(), Some("library"));
    }
}
