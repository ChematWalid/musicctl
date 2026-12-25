//! What ran, a card for each run.

use cpui::{Button, Element, IconName, Ui};

use super::cover::cover;
use super::facts::facts;
use super::menus::thing::run_menu;
use super::more_button::{more_button, row_menu};
use super::play_cover::{CoverUse, cover_button};
use super::problem::problem_with_help;
use super::remedy::remedies;
use crate::nav::Command;
use crate::state::activity::{Group, Removed, Run, RunState, Whereabouts, duration};
use crate::state::covers::Art;
use crate::state::jobs::Job;
use crate::state::loaded::Answer;
use crate::state::missing::NOT_DOWNLOADED;
use crate::state::refused::Refused;
use crate::state::remedy::remedy;
use crate::text::{ago, count_tracks, now, took};
use crate::theme::{size, space};

/// As many warnings are shown at once; more are folded.
const FEW: usize = 2;

pub fn cancel_button(ui: &mut Ui<'_>, job: &Job) -> bool {
    let name = format!("Cancel {}", job.title);
    calling_off(ui, job.cancelled).aria_label(name).disabled(!job.can_cancel()).clicked()
}

pub const CANCELLING: &str = "Cancelling…";

/// The button that ends some work, or says that this was `asked` for.
pub fn calling_off<'u, 'a>(ui: &'u mut Ui<'a>, asked: bool) -> Element<'u, 'a, Button> {
    ui.button(if asked { CANCELLING } else { "Cancel" }).outline().small().disabled(asked)
}

pub enum ItemEvent {
    /// Tell all that is known about it.
    Details,
    Cancel,
    /// Do it again.
    Again,
    /// Put this on the clipboard.
    Copy(String),
    /// Do what helps against its error.
    Remedy(Command),
    /// This batch of the trash.
    BringBack(String),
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
///
/// `choose` draws the songs that it could not download, each with what there is instead.
pub fn activity_item(
    ui: &mut Ui<'_>,
    group: &Group<'_>,
    cover: Option<&RunCover>,
    open: bool,
    choose: impl FnOnce(&mut Ui<'_>, &[Refused]),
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
            event = told(ui, run, title, open, choose).or(event.take());
            event = ways_out(ui, run, title).or(event.take());
            for removed in run.entry.iter().flat_map(|entry| &entry.removed) {
                event = went(ui, removed).or(event.take());
            }
        });
        event = used.or(event.take());
        more_button(ui, title)
    });
    row_menu(ui, &row, &more, || run_menu(group)).event.or(event)
}

/// What the run says of itself: the songs it could not download, its progress or results, why it failed, and what
/// it did.
///
/// It has no box, unlike what was just done here: this is history.
fn told(
    ui: &mut Ui<'_>,
    run: &Run<'_>,
    title: &str,
    open: bool,
    choose: impl FnOnce(&mut Ui<'_>, &[Refused]),
) -> Option<ItemEvent> {
    let summary = run.entry.and_then(|entry| entry.summary.as_deref());
    let missing = run.missing();
    let about_them = summary.filter(|text| missing.is_some() && text.contains(NOT_DOWNLOADED));
    let summary = summary.filter(|text| about_them.is_none() && run.error() != Some(text));
    let list = missing.and_then(|(words, list)| {
        let line = about_them.map_or(words, str::to_owned);
        if let Some(missing) = run.job.and_then(|job| job.missing.as_ref()) {
            ui.collapsible(line).default_open(open).children(|ui| choose(ui, &missing.songs));
            return None;
        }
        let Some(list) = list else {
            ui.text(line).muted().w_fill().selectable();
            return None;
        };
        with_button(ui, &line, ("Show the songs", format!("Show the songs: {title}"))).then_some(list)
    });
    if let Some(job) = run.job {
        own(ui, job, open);
    } else if let Some(error) = run.entry.and_then(|entry| entry.error.as_ref()) {
        let red = ui.theme().danger;
        ui.text(error).text_color(red).w_fill().selectable();
    }
    if let Some(summary) = summary {
        ui.text(summary).muted().w_fill().selectable();
    }
    list.map(ItemEvent::Remedy)
}

/// A quiet line, and what can be done about it: the text of the button, and its whole name.
fn with_button(ui: &mut Ui<'_>, text: &str, (button, name): (&str, String)) -> bool {
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        ui.text(text).muted().w_fill().selectable();
        ui.button(button).outline().small().aria_label(name).clicked()
    })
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

/// What can be done about a run that failed, also if it only missed some songs.
fn ways_out(ui: &mut Ui<'_>, run: &Run<'_>, title: &str) -> Option<ItemEvent> {
    let remedy = remedy(run.action());
    let again = run.entry.is_some_and(|entry| entry.again().is_some());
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

/// Songs that went with a playlist: a way to get them back, or what became of them.
fn went(ui: &mut Ui<'_>, removed: &Removed) -> Option<ItemEvent> {
    let Removed { playlist, songs, batch, state } = removed;
    let text = format!("{} went with {playlist}", count_tracks(songs.len()));
    let text = match state {
        Whereabouts::Trash => {
            let used = with_button(ui, &text, ("Bring back", format!("Bring back the songs of {playlist}")));
            return used.then(|| ItemEvent::BringBack(batch.clone()));
        }
        Whereabouts::Back => format!("{text}: back in the library"),
        Whereabouts::Gone => format!("{text}: deleted for good"),
        Whereabouts::Unknown => text,
    };
    ui.text(text).muted().w_fill().selectable();
    None
}

/// From where it was started.
pub(super) fn origin<'a>(run: &Run<'a>) -> &'a str {
    match run.entry.map(|entry| entry.origin.as_str()) {
        None | Some("gui") => "The GUI",
        Some("terminal") => "Terminal",
        Some("timer") => "Timer",
        Some("serve") => "Another app",
        Some(other) => other,
    }
}

/// Where, when and how long, or how often.
///
/// The date is in the words of the log, in the time zone where it was written.
fn circumstances(group: &Group<'_>) -> String {
    let run = &group.run;
    let origin = origin(run);
    let when = ago(now() - run.started());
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
///
/// Of a cancelled job the error says only that, so it is left out.
fn own(ui: &mut Ui<'_>, job: &Job, open: bool) {
    match &job.result {
        None => {
            ui.progress(job.fraction()).w_fill().aria_label(&job.title);
            if !job.message.is_empty() {
                ui.text(&job.message).muted().text_sm().w_fill();
            }
        }
        Some(Answer { value, error, warnings, actions }) => {
            if let Some(error) = error.as_ref().filter(|_| !job.cancelled) {
                problem_with_help(ui, error);
            }
            quiet(ui, warnings);
            remedies(ui, actions);
            if let Some(value) = value.as_ref().filter(|value| !value.is_null()) {
                ui.collapsible("Results").default_open(open).children(|ui| facts(ui, value));
            }
        }
    }
    if !job.log.is_empty() {
        log(ui, &job.log);
    }
}

/// Warnings: no errors, so they do not stand out.
fn quiet(ui: &mut Ui<'_>, warnings: &[String]) {
    let lines = |ui: &mut Ui<'_>| {
        for text in warnings {
            ui.text(text).muted().w_fill().selectable();
        }
    };
    if warnings.len() > FEW {
        ui.collapsible(format!("Details ({})", warnings.len())).children(lines);
    } else {
        lines(ui);
    }
}

/// How a run goes or went, in a word.
///
/// Most runs finish, so that is said quietly: what needs a look stands out.
fn outcome(ui: &mut Ui<'_>, run: &Run<'_>) {
    match run.state() {
        RunState::Running => {
            ui.spinner();
            ui.badge("Running").primary();
        }
        RunState::Cancelled => drop(ui.badge("Cancelled")),
        RunState::Failed => drop(ui.badge("Failed").danger()),
        RunState::Done if run.has_problems() => drop(ui.badge("Finished with problems").warning()),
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
