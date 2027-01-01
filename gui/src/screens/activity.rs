//! What Tarab did and does, from this window, the terminal and the timers.

use std::time::Duration;

use cpui::{IconName, Ui};

use crate::components::activity::{ItemEvent, RunCover, activity_item};
use crate::components::empty::empty;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::play_cover::CoverUse;
use crate::components::refused_songs::RefusedEvent;
use crate::components::run_details::{DETAILS, RunDetails, run_details};
use crate::screens::refused::{self, Listening};
use crate::state::activity::{Entry, Filter, Group, Run, Subject, by_day, duration};
use crate::state::covers::{Art, Covers};
use crate::state::library::{Playlist, Source};
use crate::state::picked::copy;
use crate::state::refused::Refused;
use crate::state::shared::Shared;
use crate::text::now;
use crate::theme::{size, space};

/// How often "2 minutes ago" is counted again.
const TICK: Duration = Duration::from_secs(10);

#[derive(Default)]
pub struct Activity {
    details: RunDetails,
}

impl Activity {
    /// `seen` is when the failures were last looked at, in seconds since 1970.
    ///
    /// A running duration counts in seconds.
    pub fn show(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        listening: &mut Listening<'_>,
        seen: &mut f64,
    ) {
        shared.refusals.in_sight = true;
        header(
            ui,
            shared.here.back.as_deref(),
            "Activity",
            "What Tarab did, from the GUI, the terminal and the timers.",
        );
        if shared.here.tabs.activity == Filter::Failed {
            *seen = now();
        }
        filters(ui, shared, *seen);
        loaded(ui, &shared.activity, |_, _| {});
        let used = list(ui, shared, listening);
        if let Some(used) = used {
            self.follow(ui, shared, listening, used);
        }
        run_details(ui, &self.details);
        ui.request_repaint_after(if shared.running() > 0 { Duration::from_secs(1) } else { TICK });
    }

    fn follow(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, listening: &mut Listening<'_>, used: Used) {
        match used {
            Used::Cover(about) => about.show(ui, shared),
            Used::Details(details) => {
                self.details = details;
                ui.open_dialog(DETAILS);
            }
            Used::Run(event, job, entry) => on_item(ui, shared, event, (job, entry)),
            Used::Song(event) => refused::follow(ui, shared, listening, *event),
        }
    }
}

/// The covers are taken apart, as the runs are borrowed from the rest. The results of the newest job are open at
/// first.
fn list(ui: &mut Ui<'_>, shared: &mut Shared, listening: &Listening<'_>) -> Option<Used> {
    let mut covers = std::mem::take(&mut shared.covers);
    let (runs, filter) = (shared.runs(), shared.here.tabs.activity);
    let newest = runs.iter().find_map(|run| run.job).map(|job| job.number);
    let mut used = None;
    let ((), area) = ui.key(filter as u8, |ui| {
        let list = ui.scroll().fill().pr(space::LARGE).gap(space::SMALL);
        list.children_with_response(|ui| {
            let days = by_day(runs.iter().filter(|run| run.matches(filter)).copied(), now());
            if days.is_empty() && shared.activity.value.is_some() {
                nothing(ui, filter);
            }
            for (day, groups) in days {
                ui.heading(&day);
                for group in groups {
                    used = card(ui, &group, shared, &mut covers, listening, newest).or(used.take());
                }
            }
        })
    });
    shared.covers = covers;
    if shared.activity.value.is_some() {
        shared.here.scrolled.keep(ui, &area);
    }
    used
}

/// An element is drawn when it is dropped.
fn filters(ui: &mut Ui<'_>, shared: &mut Shared, seen: f64) {
    let ended = |run: &Run<'_>| run.started() + duration(run);
    let runs = shared.runs();
    let news = runs.iter().filter(|run| run.matches(Filter::Failed) && ended(run) > seen).count();
    ui.segmented(&mut shared.here.tabs.activity).small().aria_label("Show").children(|group| {
        group.item(Filter::All, "All");
        group.item(Filter::Running, "Running");
        let failed = group.item(Filter::Failed, "Failed");
        drop(if news > 0 { failed.badge(news) } else { failed });
        group.item(Filter::Timers, "From timers");
    });
}

/// What was used of a run.
enum Used {
    Cover(About),
    Details(RunDetails),
    /// One that it could not download.
    Song(Box<RefusedEvent>),
    /// The number of its job, and its entry in the log.
    Run(ItemEvent, Option<u64>, Option<Box<Entry>>),
}

/// What the cover of a run stands for.
enum About {
    /// Its name.
    Playlist(String),
    /// Its file.
    Song(String),
}

impl About {
    /// Opens or plays it.
    fn show(self, ui: &mut Ui<'_>, shared: &mut Shared) {
        match self {
            About::Playlist(name) => {
                shared.later(ui, |model, ui| model.open(ui, Source::Playlist(name)));
            }
            About::Song(file) => shared.play_song(ui, &file),
        }
    }
}

/// Does what was asked of a run, which is a `job` of this window, an `entry` of the log, or both.
fn on_item(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    event: ItemEvent,
    (job, entry): (Option<u64>, Option<Box<Entry>>),
) {
    match (event, job, entry) {
        (ItemEvent::Cancel, Some(number), _) => shared.cancel(ui, number),
        (ItemEvent::Again, _, Some(entry)) => shared.again(ui, &entry),
        (ItemEvent::Copy(text), ..) => copy(ui, &text, "Copied"),
        (ItemEvent::BringBack(batch), ..) => shared.bring_back(ui, &batch),
        (ItemEvent::Remedy(command), ..) => ui.trigger(command),
        _ => {}
    }
}

/// A run with its cover; the results of the job `newest` are open.
///
/// A job keeps its key when the log begins to know it.
fn card(
    ui: &mut Ui<'_>,
    group: &Group<'_>,
    shared: &Shared,
    covers: &mut Covers,
    listening: &Listening<'_>,
    newest: Option<u64>,
) -> Option<Used> {
    let (run, playlists) = (group.run, shared.known_playlists());
    let open = run.job.is_some_and(|job| Some(job.number) == newest);
    let key = (run.job.map(|job| job.number), run.entry.filter(|_| run.job.is_none()).map(|e| &e.id));
    let (cover, about) = run.subject(playlists).map(|it| about(ui, it, playlists, covers)).unzip();
    let mut song = None;
    let choose = |ui: &mut Ui<'_>, songs: &[Refused]| {
        let left: Vec<_> = songs.iter().filter(|song| !shared.refusals.is_settled(song)).collect();
        if left.is_empty() {
            ui.text("Another result was added for each of them.").muted();
        }
        song = refused::draw(ui, shared, covers, listening, &left, false);
    };
    let used = ui.key(key, |ui| activity_item(ui, group, cover.as_ref(), open, choose));
    if let Some(event) = song {
        return Some(Used::Song(Box::new(event)));
    }
    match used? {
        ItemEvent::Cover => about.flatten().map(Used::Cover),
        ItemEvent::Details => Some(Used::Details(RunDetails::of(&run))),
        event => Some(Used::Run(event, run.job.map(|job| job.number), run.entry.cloned().map(Box::new))),
    }
}

/// The cover of what a run was about, and that thing if it is still there.
fn about(
    ui: &Ui<'_>,
    subject: Subject<'_>,
    playlists: &[Playlist],
    covers: &mut Covers,
) -> (RunCover, Option<About>) {
    match subject {
        Subject::Playlist(name) => {
            let playlist = playlists.iter().find(|playlist| playlist.name == name);
            let art =
                playlist.map_or(Art::None, |playlist| covers.playlist(ui, &playlist.front, size::COVER_ROW));
            let does = playlist.map(|_| (CoverUse::Open, format!("Open {name}")));
            (RunCover { art, does }, playlist.map(|_| About::Playlist(name.to_owned())))
        }
        Subject::Song(label) => {
            let (art, file) = (covers.song(ui, &label, size::COVER_ROW), covers.file_of(&label));
            let does = file.as_ref().map(|_| (CoverUse::Play, format!("Play {label}")));
            (RunCover { art, does }, file.map(About::Song))
        }
    }
}

fn nothing(ui: &mut Ui<'_>, filter: Filter) {
    let about = "Syncs, downloads and changes appear here with their results.";
    match filter {
        Filter::All => empty(ui, IconName::Clock, "Nothing has run yet", about),
        Filter::Running => empty(ui, IconName::Clock, "Nothing runs now", ""),
        Filter::Failed => empty(ui, IconName::Success, "Nothing failed", ""),
        Filter::Timers => empty(ui, IconName::Clock, "No timer has run yet", ""),
    }
}
