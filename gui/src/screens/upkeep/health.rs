//! Problems of the library, and their repair.

use cpui::{IconName, Ui};

use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::screens::previews;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::state::upkeep::{Finding, Health, fix_command};
use crate::theme::space;

pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, slot: &mut Loaded<Health>) {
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
    loaded(ui, slot, |ui, health| {
        if health.findings.is_empty() {
            empty(ui, IconName::Success, "No problems", "");
        }
        for (i, finding) in health.findings.iter().enumerate() {
            ui.key(i, |ui| alert(ui, finding));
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
    if finding.fixable {
        alert.title("Can be fixed here");
    }
}
