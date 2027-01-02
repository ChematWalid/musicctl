//! Problems of the library, and their repair.

use cpui::{IconName, Ui};

use crate::components::empty::empty;
use crate::components::findings::finding_group;
use crate::components::loaded::loaded;
use crate::components::section::section;
use crate::screens::previews;
use crate::screens::refused::{self, Listening};
use crate::state::shared::Shared;
use crate::state::upkeep::{Finding, Health, Upkeep, fix_command, orphans_command};
use crate::text::count;
use crate::theme::space;

pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, upkeep: &mut Upkeep, listening: &mut Listening<'_>) {
    ui.text("Checks the programs, files, links and playlists that Tarab needs.").muted().w_fill();
    check(ui, shared, upkeep);
    previews::show(ui, shared, &orphans_command());
    let busy = upkeep.health.loading;
    loaded(ui, &upkeep.health, |ui, health| {
        let known = health.findings.iter().filter_map(|finding| finding.song.clone());
        let songs = shared.refusals.missing(known);
        let (here, yours) = (health.groups(true), health.groups(false));
        if songs.is_empty() && here.is_empty() && yours.is_empty() {
            empty(ui, IconName::Success, "No problems", "");
        }
        if !here.is_empty() {
            repairs(ui, shared, health, busy, &here);
        }
        if !yours.is_empty() {
            part(ui, |ui| {
                ui.heading("Needs you");
                groups(ui, &yours, false);
            });
        }
        if !songs.is_empty() {
            let about = "A sync could not download them. One that you add here is known to the next sync.";
            section(ui, "Missing songs", about, |ui| {
                refused::show(ui, shared, listening, &songs.iter().collect::<Vec<_>>(), false);
            });
        }
    });
}

fn check(ui: &mut Ui<'_>, shared: &mut Shared, upkeep: &mut Upkeep) {
    ui.flow().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
        let busy = upkeep.health.loading;
        let check = ui.button("Check").icon(IconName::Search).primary().disabled(busy).response();
        if check.clicked() {
            shared.check_health(ui, &mut upkeep.health);
        }
        if upkeep.was_repaired && !busy {
            upkeep.was_repaired = false;
            ui.focus(&check);
        }
        if upkeep.is_old && upkeep.health.value.is_some() && !busy {
            ui.text("Something changed since this check.").muted().text_sm();
        }
    });
}

/// What can be repaired at once. The button for it is beside the title, as it is for all of them.
fn repairs(ui: &mut Ui<'_>, shared: &mut Shared, health: &Health, busy: bool, found: &[Vec<&Finding>]) {
    part(ui, |ui| {
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            ui.heading("Can be fixed here");
            let name = format!("Fix {}…", count(health.fixable(), "problem"));
            if ui.button(name).icon(IconName::Wrench).outline().disabled(busy).clicked() {
                shared.fix_health(ui, health);
            }
            previews::offer(ui, shared, "Fix", &fix_command(), busy);
        });
        previews::show(ui, shared, &fix_command());
        groups(ui, found, true);
    });
}

/// Its findings are farther from each other than each is from its button.
fn part(ui: &mut Ui<'_>, body: impl FnOnce(&mut Ui<'_>)) {
    ui.column().w_fill().pb(space::PAGE).gap(space::LARGE).children(body);
}

fn groups(ui: &mut Ui<'_>, all: &[Vec<&Finding>], can_repair: bool) {
    for (i, group) in all.iter().enumerate() {
        ui.key(i, |ui| finding_group(ui, group, can_repair));
    }
}
