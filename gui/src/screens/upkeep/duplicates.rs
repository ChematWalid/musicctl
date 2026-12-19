//! Files with the same recording.

use cpui::{IconName, Ui};
use serde::Deserialize;
use serde_json::{Map, Value};

use crate::args;
use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::components::problem::problem;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::text::scalar;
use crate::theme::space;

#[derive(Default)]
pub struct Duplicates {
    found: Loaded<Found>,
}

#[derive(Deserialize)]
struct Found {
    groups: Vec<Group>,
    /// The files that took the place of others; empty after a look without a merge.
    merged: Map<String, Value>,
    trash: String,
    failed: Vec<Value>,
}

#[derive(Deserialize)]
struct Group {
    keep: String,
    others: Vec<String>,
}

impl Duplicates {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let about = "Finds files with the same recording. Merging keeps the best one in every playlist and \
                     moves the others to a trash folder.";
        ui.text(about).muted().w_fill();
        let found = self.found.value.as_ref().filter(|found| found.merged.is_empty());
        let groups = found.map_or(0, |found| found.groups.len());
        ui.row().gap(space::SMALL).children(|ui| {
            let find = ui.button("Look for duplicates").icon(IconName::Search).primary();
            if find.disabled(self.found.loading).clicked() {
                look(ui, shared, &mut self.found, args!["duplicates"]);
            }
            let merge = groups > 0 && {
                let merge = ui.button("Merge all…").icon(IconName::GitMerge).outline();
                merge.disabled(self.found.loading).clicked()
            };
            if merge {
                let text = "Keeps one file of each group, the one named first. The others go to a trash \
                            folder, and playlists use the file that stays.";
                shared.ask(ui, "Merge duplicates?", text, "Merge", |gui, ui| {
                    let slot = &mut gui.upkeep.duplicates.found;
                    look(ui, &mut gui.shared, slot, args!["duplicates", "--merge"]);
                });
            }
        });
        loaded(ui, &self.found, |ui, found| {
            for failed in &found.failed {
                problem(ui, &format!("Not merged: {}", scalar(failed).unwrap_or_else(|| failed.to_string())));
            }
            if !found.merged.is_empty() {
                let count = found.merged.len();
                let files = if count == 1 { "1 file was" } else { &format!("{count} files were") };
                let text = format!("{files} merged. What was replaced is in {}.", found.trash);
                ui.text(text).w_fill().selectable();
                return;
            }
            if found.groups.is_empty() {
                empty(ui, IconName::Success, "No duplicates", "");
            }
            for (i, group) in found.groups.iter().enumerate() {
                ui.key(i, |ui| {
                    ui.column().w_fill().p(space::MEDIUM).gap(space::TIGHT).bordered().rounded_md().children(
                        |ui| {
                            ui.text(format_args!("Keep: {}", group.keep)).truncate().w_fill();
                            for other in &group.others {
                                ui.text(format_args!("Same: {other}")).muted().truncate().w_fill();
                            }
                        },
                    );
                });
            }
        });
    }
}

fn look(ui: &Ui<'_>, shared: &mut Shared, slot: &mut Loaded<Found>, args: Vec<String>) {
    shared.read_job(ui, "Look for duplicates", slot, |gui| &mut gui.upkeep.duplicates.found, args);
}
