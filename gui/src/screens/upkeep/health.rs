//! Problems of the library, and their repair.

use cpui::{IconName, Ui};
use serde::Deserialize;

use crate::args;
use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::state::jobs::report;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::theme::space;

#[derive(Default)]
pub struct Health {
    report: Loaded<Report>,
}

#[derive(Deserialize)]
struct Report {
    findings: Vec<Finding>,
}

fn check(ui: &Ui<'_>, shared: &mut Shared, slot: &mut Loaded<Report>) {
    shared.read_job(ui, "Look for problems", slot, |g| &mut g.upkeep.health.report, args!["doctor"]);
}

#[derive(Deserialize)]
struct Finding {
    severity: String,
    message: String,
    #[serde(default)]
    fixable: bool,
}

impl Health {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.text("Checks the programs, files, links and playlists that musicctl needs.").muted().w_fill();
        let fixable = self.report.value.iter().flat_map(|h| &h.findings).filter(|f| f.fixable).count();
        ui.row().gap(space::SMALL).children(|ui| {
            let slot = &mut self.report;
            if ui.button("Check").icon(IconName::Search).primary().disabled(slot.loading).clicked() {
                check(ui, shared, slot);
            }
            if fixable > 0
                && ui
                    .button(format_args!("Fix {fixable}…"))
                    .icon(IconName::Wrench)
                    .outline()
                    .disabled(slot.loading)
                    .clicked()
            {
                let text = "Repairs what can be repaired. Changes to playlists can be undone.";
                shared.ask(ui, "Fix problems?", text, "Fix", |gui, ui| {
                    gui.upkeep.health.report.begin();
                    // Its findings are those from before the repair: look again.
                    gui.shared.start(ui, "Fix problems", args!["doctor", "--fix"], |gui, ui, result| {
                        report(gui, ui, "Fix problems", result);
                        check(ui, &mut gui.shared, &mut gui.upkeep.health.report);
                    });
                });
            }
        });
        loaded(ui, &self.report, |ui, report| {
            if report.findings.is_empty() {
                empty(ui, IconName::Success, "No problems", "");
            }
            for (i, finding) in report.findings.iter().enumerate() {
                ui.key(i, |ui| {
                    let alert = ui.alert(&finding.message);
                    let alert = match finding.severity.as_str() {
                        "error" => alert.danger(),
                        "warning" => alert.warning(),
                        _ => alert,
                    };
                    if finding.fixable {
                        alert.title("Can be fixed here");
                    }
                });
            }
        });
    }
}
