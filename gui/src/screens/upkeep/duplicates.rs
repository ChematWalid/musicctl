//! Files with the same recording.

use cpui::{IconName, Ui};

use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::components::problem::problem;
use crate::screens::previews;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::state::upkeep::{Duplicates, Group, merge_command};
use crate::text::scalar;
use crate::theme::space;

pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, slot: &mut Loaded<Duplicates>) {
    let about = "Finds files with the same recording. Merging keeps the best one in every playlist and \
                 moves the others to a trash folder.";
    ui.text(about).muted().w_fill();
    let found = slot.value.as_ref().filter(|found| found.merged.is_empty());
    let groups = found.map_or(0, |found| found.groups.len());
    ui.row().gap(space::SMALL).children(|ui| {
        let find = ui.button("Look for duplicates").icon(IconName::Search).primary();
        if find.disabled(slot.loading).clicked() {
            shared.find_duplicates(ui, slot);
        }
        if groups > 0 {
            let merge = ui.button("Merge all…").icon(IconName::GitMerge).outline();
            if merge.disabled(slot.loading).clicked() {
                shared.merge_duplicates(ui);
            }
            previews::offer(ui, shared, "Merge all", &merge_command(), slot.loading);
        }
    });
    previews::show(ui, shared, &merge_command());
    loaded(ui, slot, result);
}

fn result(ui: &mut Ui<'_>, found: &Duplicates) {
    for failed in &found.failed {
        let file = scalar(failed).unwrap_or_else(|| failed.to_string());
        let why = "Another program may be using it. Look for duplicates again later.";
        problem(ui, &format!("{file} was not merged. {why}"));
    }
    if !found.merged.is_empty() {
        let count = found.merged.len();
        let files = if count == 1 { "1 file was" } else { &format!("{count} files were") };
        let text = format!("{files} merged. What was replaced is in {}.", found.trash);
        ui.text(text).w_fill().selectable();
        return;
    }
    if !found.different_audio.is_empty() {
        ui.column().w_fill().gap(space::TIGHT).children(|ui| {
            ui.text("These have the same name but sound different, so both stay:").w_fill();
            for pair in &found.different_audio {
                ui.text(pair.join(" | ")).muted().w_fill().selectable();
            }
        });
    }
    if found.groups.is_empty() {
        empty(ui, IconName::Success, "No duplicates", compared(found.by_sound));
    }
    for (i, group) in found.groups.iter().enumerate() {
        ui.key(i, |ui| card(ui, group));
    }
}

/// Files that the list of problems names as alike may be no duplicates, so it says why.
fn compared(by_sound: bool) -> &'static str {
    if by_sound {
        "Files with the same artist and title were compared by their version, length and sound."
    } else {
        "Files with the same artist and title were compared by their version and length only. Install fpcalc \
         (Chromaprint) to compare their sound too."
    }
}

fn card(ui: &mut Ui<'_>, group: &Group) {
    ui.column().w_fill().p(space::MEDIUM).gap(space::TIGHT).bordered().rounded_md().children(|ui| {
        ui.text(format_args!("Keep: {}", group.keep)).w_fill();
        for other in &group.others {
            ui.text(format_args!("Same: {other}")).muted().w_fill();
        }
    });
}
