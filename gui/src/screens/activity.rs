//! Long work, its progress, results and log.

use cpui::{IconName, Ui};

use crate::components::activity::activity_item;
use crate::components::empty::empty;
use crate::state::jobs::PROBLEM;
use crate::state::shared::Shared;
use crate::theme::space;

pub fn show(ui: &mut Ui<'_>, shared: &mut Shared) {
    ui.close_toast(PROBLEM);
    ui.title("Activity");
    if shared.jobs.all().is_empty() {
        let about = "Syncs, downloads and other long work appear here with their results.";
        empty(ui, IconName::Clock, "Nothing has run yet", about);
        return;
    }
    let mut cancel = None;
    ui.scroll().fill().gap(space::MEDIUM).children(|ui| {
        for (i, job) in shared.jobs.all().iter().enumerate() {
            if ui.key(job.number, |ui| activity_item(ui, job, i == 0)) {
                cancel = Some(job.number);
            }
        }
    });
    if let Some(number) = cancel {
        shared.cancel(ui, number);
    }
}
