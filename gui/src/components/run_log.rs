//! What a job said on the way.

use cpui::Ui;

use crate::state::jobs::Job;
use crate::theme::space;

const LEVELS: [&str; 4] = ["info", "warning", "error", "critical"];

/// The lines of its log, without what its result tells already.
pub fn run_log(ui: &mut Ui<'_>, job: &Job) {
    let told = |line: &str| {
        job.result.as_ref().is_some_and(|result| {
            result.error.as_deref().is_some_and(|error| error.contains(line))
                || result.warnings.iter().any(|warning| warning.contains(line))
        })
    };
    let lines: Vec<_> = job.log.iter().map(|line| message(line)).filter(|line| !told(line)).collect();
    if lines.is_empty() {
        return;
    }
    ui.collapsible(format!("Log ({})", lines.len())).children(|ui| {
        ui.column().w_fill().gap(space::HAIR).children(|ui| {
            for line in lines {
                ui.text(line).text_sm().muted().w_fill().selectable();
            }
        });
    });
}

/// `line` without its level: where it stands says how much it matters.
fn message(line: &str) -> &str {
    line.split_once(": ").filter(|(level, _)| LEVELS.contains(level)).map_or(line, |(_, text)| text)
}
