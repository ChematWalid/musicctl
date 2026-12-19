//! Long work: one line about what runs now, and a card for each job.

use cpui::Ui;

use super::facts::facts;
use super::problem::problem;
use crate::state::jobs::Job;
use crate::state::loaded::Answer;
use crate::theme::{size, space};

pub enum StripEvent {
    /// Show all work.
    Show,
    Cancel,
}

/// The line above the player bar about `job`, and how many `more` run.
pub fn activity_strip(ui: &mut Ui<'_>, job: &Job, more: usize) -> Option<StripEvent> {
    let mut event = None;
    let strip = ui.row().w_fill().px(space::LARGE).py(space::SMALL).gap(space::MEDIUM);
    strip.items_center().bg_surface().children(|ui| {
        ui.spinner();
        ui.text(&job.title).truncate();
        let fraction = job.fraction();
        ui.progress(fraction).w(size::JOB_PROGRESS).aria_label(&job.title);
        if fraction.is_some() {
            // Downloads count to 100: the same as a percentage.
            let count = match job.total {
                100.0 => format!("{} %", job.done),
                total => format!("{} of {total}", job.done),
            };
            ui.text(count).muted().text_sm().tabular_nums(true);
        }
        ui.text(&job.message).muted().text_sm().truncate().w_fill();
        if more > 0 {
            ui.text(format_args!("and {more} more")).muted().text_sm();
        }
        if ui.button("Show").ghost().small().aria_label("Show activity").clicked() {
            event = Some(StripEvent::Show);
        }
        if cancel_button(ui, job) {
            event = Some(StripEvent::Cancel);
        }
    });
    event
}

fn cancel_button(ui: &mut Ui<'_>, job: &Job) -> bool {
    let text = if job.cancelled { "Cancelling…" } else { "Cancel" };
    ui.button(text)
        .outline()
        .small()
        .aria_label(format_args!("Cancel {}", job.title))
        .disabled(!job.can_cancel())
        .clicked()
}

/// A card with the progress or the result of `job`, and its log. Returns whether to cancel it.
pub fn activity_item(ui: &mut Ui<'_>, job: &Job, open: bool) -> bool {
    let mut cancel = false;
    ui.card().w_fill().children(|ui| {
        ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
            ui.heading(&job.title).truncate().w_fill();
            if job.result.is_none() {
                ui.spinner();
                cancel = cancel_button(ui, job);
            } else {
                outcome(ui, job);
            }
        });
        match &job.result {
            None => {
                ui.progress(job.fraction()).w_fill();
                if !job.message.is_empty() {
                    ui.text(&job.message).muted().text_sm().w_fill();
                }
            }
            Some(Answer { value, error, warnings }) => {
                for text in error.iter().chain(warnings) {
                    problem(ui, text);
                }
                if let Some(value) = value.as_ref().filter(|value| !value.is_null()) {
                    ui.collapsible("Results").default_open(open).children(|ui| facts(ui, value));
                }
            }
        }
        if !job.log.is_empty() {
            log(ui, &job.log);
        }
    });
    cancel
}

/// How an ended job went, in a word.
fn outcome(ui: &mut Ui<'_>, job: &Job) {
    let Some(Answer { value, error, warnings }) = &job.result else { return };
    if job.cancelled {
        ui.badge("Cancelled");
    } else if error.is_some() && value.is_none() {
        ui.badge("Failed").danger();
    } else if error.is_some() || !warnings.is_empty() {
        ui.badge("Finished with problems").warning();
    } else {
        ui.badge("Finished").success();
    }
}

fn log(ui: &mut Ui<'_>, lines: &[String]) {
    ui.collapsible(format!("Log ({})", lines.len())).children(|ui| {
        ui.column().w_fill().gap(space::HAIR).children(|ui| {
            for line in lines {
                ui.text(line).mono().text_sm().muted().w_fill().selectable();
            }
        });
    });
}
