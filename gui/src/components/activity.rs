//! What ran: one line about what runs now, and a card for each run.

use cpui::{IconName, Ui};

use super::cover::cover;
use super::facts::facts;
use super::menus::thing::run_menu;
use super::more_button::{more_button, row_menu};
use super::play_cover::{CoverUse, cover_button};
use super::problem::problem;
use super::remedy::remedy;
use crate::nav::Command;
use crate::state::activity::{Filter, Group, Run, RunState, duration};
use crate::state::covers::Art;
use crate::state::jobs::Job;
use crate::state::loaded::Answer;
use crate::text::{ago, now, took};
use crate::theme::{self, size, space};

pub enum StripEvent {
    /// Show all work.
    Show,
    Cancel,
}

/// The line above the player bar about `job`, and how many `more` run.
pub fn activity_strip(ui: &mut Ui<'_>, job: &Job, more: usize) -> Option<StripEvent> {
    let mut event = None;
    let shelf = theme::shelf(&ui.theme());
    let strip = ui.row().w_fill().h(size::ACTIVITY_STRIP).px(space::LARGE).gap(space::MEDIUM);
    strip.items_center().bg(shelf).children(|ui| {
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

pub enum ItemEvent {
    Cancel,
    /// Do it again.
    Again,
    /// Put this on the clipboard.
    Copy(String),
    /// Do what helps against its error.
    Remedy(Command),
    /// Its cover was clicked.
    Cover,
}

/// The cover of what a run was about.
pub struct RunCover {
    pub art: Art,
    /// What a click on it does, and how that is called; `None` when the thing is gone.
    pub does: Option<(CoverUse, String)>,
}

/// How a run goes or went, with the `cover` of what it was about, if that is known. `open` shows its results.
pub fn activity_item(
    ui: &mut Ui<'_>,
    group: &Group<'_>,
    cover: Option<&RunCover>,
    open: bool,
) -> Option<ItemEvent> {
    let run = &group.run;
    let mut event = None;
    let title = run.job.map(|job| &job.title).or(run.entry.map(|entry| &entry.title));
    let title = title.map_or("", String::as_str);
    let row = ui.row().w_fill().py(space::SMALL).gap(space::MEDIUM).items_start();
    let (more, row) = row.children_with_response(|ui| {
        let used = picture(ui, cover, title);
        ui.column().w_fill().gap(space::SMALL).children(|ui| {
            ui.row().w_fill().min_h(size::COVER_ROW).gap(space::SMALL).items_center().children(|ui| {
                ui.column().w_fill().gap(space::HAIR).children(|ui| {
                    ui.text(title).font_medium().truncate().w_fill();
                    ui.text(circumstances(group)).muted().text_sm();
                });
                outcome(ui, run);
                if let Some(job) = run.job.filter(|job| job.result.is_none()) {
                    event = cancel_button(ui, job).then_some(ItemEvent::Cancel);
                }
            });
            told(ui, run, open);
            event = ways_out(ui, run, title).or(event.take());
        });
        event = used.or(event.take());
        more_button(ui, title)
    });
    row_menu(ui, &row, &more, || run_menu(group)).event.or(event)
}

/// What the run says of itself: its progress or results, why it failed, and what it did.
fn told(ui: &mut Ui<'_>, run: &Run<'_>, open: bool) {
    if let Some(job) = run.job {
        own(ui, job, open);
    } else if let Some(error) = run.entry.and_then(|entry| entry.error.as_ref()) {
        // Not a box like for what this window just did: this is history.
        let red = ui.theme().danger;
        ui.text(error).text_color(red).w_fill().selectable();
    }
    if let Some(summary) = run.entry.and_then(|entry| entry.summary.as_ref()) {
        ui.text(summary).muted().w_fill().selectable();
    }
}

/// The cover, or a sign in its place.
fn picture(ui: &mut Ui<'_>, picture: Option<&RunCover>, title: &str) -> Option<ItemEvent> {
    match picture {
        Some(RunCover { art, does: Some((does, label)) }) => {
            let button = cover_button(ui, (art, title, size::COVER_ROW), *does, label, true);
            return button.clicked().then_some(ItemEvent::Cover);
        }
        Some(RunCover { art, does: None }) => cover(ui, art, title, size::COVER_ROW),
        None => {
            let quiet = ui.theme().muted_foreground;
            let place = ui.row().size(size::COVER_ROW, size::COVER_ROW).center().bg_muted().rounded_sm();
            place.children(|ui| drop(ui.icon(IconName::Music).text_color(quiet)));
        }
    }
    None
}

/// What can be done about a run that failed.
fn ways_out(ui: &mut Ui<'_>, run: &Run<'_>, title: &str) -> Option<ItemEvent> {
    let failed = run.matches(Filter::Failed);
    let remedy = remedy(run.action()).filter(|_| failed);
    let again = run.state() == RunState::Failed && run.entry.is_some_and(|entry| entry.again().is_some());
    if remedy.is_none() && !again {
        return None;
    }
    let mut event = None;
    ui.row().gap(space::SMALL).children(|ui| {
        if let Some((name, command)) = remedy
            && ui.button(name).outline().small().clicked()
        {
            event = Some(ItemEvent::Remedy(command));
        }
        let name = format_args!("Try again: {title}");
        if again && ui.button("Try again").outline().small().aria_label(name).clicked() {
            event = Some(ItemEvent::Again);
        }
    });
    event
}

/// Where, when and how long, or how often.
fn circumstances(group: &Group<'_>) -> String {
    let run = &group.run;
    let origin = match run.entry.map(|entry| entry.origin.as_str()) {
        None | Some("gui") => "This app",
        Some("terminal") => "Terminal",
        Some("timer") => "Timer",
        Some("serve") => "Another app",
        Some(other) => other,
    };
    let when = ago(now() - run.started());
    // The log's own words: the date is in the time zone where it was written.
    let date = run.entry.and_then(|entry| entry.at.get(..16)).map(|at| at.replace('T', " "));
    let when = when.or(date).unwrap_or_default();
    let took = took(duration(run));
    match run.state() {
        RunState::Running => format!("{origin} · started {when} · {took} so far"),
        _ if group.times > 1 => format!("{origin} · {} times, last {when}", group.times),
        _ => format!("{origin} · {when} · took {took}"),
    }
}

/// What only this window knows about a job: its progress or its result, and its log.
fn own(ui: &mut Ui<'_>, job: &Job, open: bool) {
    match &job.result {
        None => {
            ui.progress(job.fraction()).w_fill().aria_label(&job.title);
            if !job.message.is_empty() {
                ui.text(&job.message).muted().text_sm().w_fill();
            }
        }
        Some(Answer { value, error, warnings }) => {
            // Of a cancelled job the error says only that.
            let error = error.as_deref().filter(|_| !job.cancelled);
            for text in error.into_iter().chain(warnings.iter().map(String::as_str)) {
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
}

/// How a run goes or went, in a word.
fn outcome(ui: &mut Ui<'_>, run: &Run<'_>) {
    match run.state() {
        RunState::Running => {
            ui.spinner();
            ui.badge("Running").primary();
        }
        RunState::Cancelled => drop(ui.badge("Cancelled")),
        RunState::Failed => drop(ui.badge("Failed").danger()),
        RunState::Done if run.has_problems() => drop(ui.badge("Finished with problems").warning()),
        // Most do: what needs a look stands out then.
        RunState::Done => drop(ui.text("Finished").muted().text_sm()),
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
