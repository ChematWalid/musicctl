//! Words of a language, with what they mean.

use cpui::Ui;
use serde_json::{Map, Value};

pub fn query_reference(ui: &mut Ui<'_>, title: &str, entries: &Map<String, Value>) {
    ui.heading(title);
    ui.key(title, |ui| {
        ui.description_list().children(|list| {
            for (name, about) in entries {
                list.key(name, |list| list.item(name).text(about.as_str().unwrap_or_default()));
            }
        });
    });
}
