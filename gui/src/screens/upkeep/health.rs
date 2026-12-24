//! Problems of the library, and their repair.

use cpui::{IconName, Ui};

use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::components::remedy::remedies;
use crate::components::section::section;
use crate::screens::previews;
use crate::screens::refused::{self, Listening};
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::state::upkeep::{Finding, Health, fix_command, orphans_command};
use crate::theme::space;

pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, slot: &mut Loaded<Health>, listening: &mut Listening<'_>) {
    ui.text("Checks the programs, files, links and playlists that musicctl needs.").muted().w_fill();
    let fixable = slot.value.iter().flat_map(|h| &h.findings).filter(|f| f.fixable).count();
    ui.row().gap(space::SMALL).children(|ui| {
        if ui.button("Check").icon(IconName::Search).primary().disabled(slot.loading).clicked() {
            shared.check_health(ui, slot);
        }
        if fixable > 0 {
            let fix = ui.button(format_args!("Fix {fixable}…")).icon(IconName::Wrench).outline();
            if fix.disabled(slot.loading).clicked() {
                shared.fix_health(ui);
            }
            previews::offer(ui, shared, "Fix", &fix_command(), slot.loading);
        }
    });
    previews::show(ui, shared, &fix_command());
    previews::show(ui, shared, &orphans_command());
    loaded(ui, slot, |ui, health| {
        let known = health.findings.iter().filter_map(|finding| finding.song.clone());
        let songs = shared.refusals.missing(known);
        let others: Vec<_> = health.findings.iter().filter(|finding| finding.song.is_none()).collect();
        if songs.is_empty() && others.is_empty() {
            empty(ui, IconName::Success, "No problems", "");
        }
        for (i, finding) in others.into_iter().enumerate() {
            ui.key(i, |ui| alert(ui, finding));
        }
        if !songs.is_empty() {
            let about = "A sync could not download them. One that you add here is known to the next sync.";
            section(ui, "Missing songs", about, |ui| {
                refused::show(ui, shared, listening, &songs.iter().collect::<Vec<_>>(), false);
            });
        }
    });
}

fn alert(ui: &mut Ui<'_>, finding: &Finding) {
    let alert = ui.alert(&finding.message);
    let alert = match finding.severity.as_str() {
        "error" => alert.danger(),
        "warning" => alert.warning(),
        _ => alert,
    };
    drop(if finding.fixable { alert.title("Can be fixed here") } else { alert });
    remedies(ui, &[finding.action]);
}
