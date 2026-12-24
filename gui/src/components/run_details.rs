//! All that is known about a run, in words.

use cpui::Ui;

use super::activity::origin;
use super::own_keys::take_keys;
use crate::state::activity::{Run, RunState, duration};
use crate::text::{date, took};
use crate::theme::{size, space};

/// It is open after `ui.open_dialog(DETAILS)`.
pub const DETAILS: &str = "run-details";

/// A run as it was when somebody asked for it.
#[derive(Default)]
pub struct RunDetails {
    title: String,
    /// What it is, and the words for it.
    facts: Vec<(&'static str, String)>,
    log: String,
}

impl RunDetails {
    pub fn of(run: &Run<'_>) -> RunDetails {
        let title = run.job.map(|job| job.title.clone()).or(run.entry.map(|entry| entry.title.clone()));
        let command = run.entry.map(|entry| entry.command.as_str()).filter(|command| !command.is_empty());
        let summary = run.entry.and_then(|entry| entry.summary.clone());
        let state = match run.state() {
            RunState::Running => "Running",
            RunState::Cancelled => "Cancelled",
            RunState::Failed => "Failed",
            RunState::Done => "Finished",
        };
        let facts = [
            ("Result", state.to_owned()),
            ("Error", run.error().unwrap_or_default().to_owned()),
            ("Message", summary.unwrap_or_default()),
            ("Started", started(run)),
            ("Took", took(duration(run))),
            ("Started from", origin(run).to_owned()),
            ("Command", command.map(|command| format!("musicctl {command}")).unwrap_or_default()),
        ];
        RunDetails {
            title: title.unwrap_or_default(),
            facts: facts.into_iter().filter(|(_, text)| !text.is_empty()).collect(),
            log: run.job.map(|job| job.log.join("\n")).unwrap_or_default(),
        }
    }
}

/// In the words of the log, in the time zone where it was written.
fn started(run: &Run<'_>) -> String {
    let logged = run.entry.and_then(|entry| entry.at.get(..16)).map(|at| at.replace('T', " "));
    logged.unwrap_or_else(|| date(run.started()))
}

pub fn run_details(ui: &mut Ui<'_>, details: &RunDetails) {
    ui.dialog(DETAILS).title(&details.title).children(|ui| {
        take_keys();
        ui.scroll().w_fill().max_h(size::VERSIONS_MAX).gap(space::MEDIUM).children(|ui| {
            ui.description_list().children(|list| {
                for (name, text) in &details.facts {
                    list.key(name, |list| list.item(name).text(text));
                }
            });
            if !details.log.is_empty() {
                ui.text(&details.log).mono().text_sm().muted().w_fill().selectable();
            }
        });
        ui.row().w_fill().justify_end().children(|ui| {
            if ui.button("Close").outline().clicked() {
                ui.close_dialog(DETAILS);
            }
        });
    });
}
