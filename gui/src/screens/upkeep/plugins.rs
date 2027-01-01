//! The user's plugins.

use cpui::Ui;
use serde_json::Value;

use crate::components::facts::facts;
use crate::components::loaded::loaded;
use crate::components::remedy::helps;
use crate::state::loaded::Loaded;
use crate::state::problem::Problem;
use crate::state::shared::Shared;
use crate::theme::space;

pub fn show(ui: &mut Ui<'_>, shared: &Shared, slot: &mut Loaded<Value>) {
    if slot.is_new() {
        shared.read_plugins(ui, slot);
    }
    ui.text("Python files in this folder add commands, sources and players.").muted().w_fill();
    loaded(ui, slot, |ui, found| {
        problems(ui, found);
        facts(ui, found);
    });
}

/// What cannot be used, and the way to the files: only who wrote them can correct them.
fn problems(ui: &mut Ui<'_>, found: &Value) {
    let text = |value: &Value| value.as_str().filter(|text| !text.is_empty()).map(str::to_owned);
    let files = found["files"].as_array().into_iter().flatten();
    let of_files =
        files.filter_map(|file| Some(format!("{}: {}", text(&file["file"])?, text(&file["problem"])?)));
    let all: Vec<_> = text(&found["problem"]).into_iter().chain(of_files).collect();
    if all.is_empty() {
        return;
    }
    ui.column().w_fill().gap(space::TIGHT).children(|ui| {
        for why in &all {
            ui.alert(why).warning();
        }
        helps(ui, &Problem { folder: text(&found["directory"]).unwrap_or_default(), ..Problem::default() });
    });
}
