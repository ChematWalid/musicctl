//! What musicctl did and does, from this window, the terminal and the timers.

use std::time::Duration;

use cpui::{IconName, Ui};

use crate::components::activity::{ItemEvent, activity_item};
use crate::components::empty::empty;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::state::activity::{Entry, Filter, Group, Kind, Run, Subject, by_day, duration};
use crate::state::covers::{Art, Covers};
use crate::state::library::Playlist;
use crate::state::picked::copy;
use crate::state::shared::Shared;
use crate::text::now;
use crate::theme::{size, space};

/// How often "2 minutes ago" is counted again.
const TICK: Duration = Duration::from_secs(10);

#[derive(Default)]
pub struct Activity {
    filter: Filter,
}

impl Activity {
    /// `seen` is when the failures were last looked at, in seconds since 1970.
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, seen: &mut f64) {
        header(ui, "Activity", "What musicctl did, from this app, the terminal and the timers.");
        if self.filter == Filter::Failed {
            *seen = now();
        }
        self.filters(ui, shared, *seen);
        loaded(ui, &shared.activity, |_, _| {});
        // Apart, as the runs are borrowed from the rest.
        let mut covers = std::mem::take(&mut shared.covers);
        let runs = shared.runs();
        // The results of the newest job are open at first.
        let newest = runs.iter().find_map(|run| run.job).map(|job| job.number);
        let mut event = None;
        ui.key(self.filter as u8, |ui| {
            ui.scroll().fill().pr(space::LARGE).gap(space::SMALL).children(|ui| {
                let days = by_day(runs.iter().filter(|run| run.matches(self.filter)).copied(), now());
                if days.is_empty() && shared.activity.value.is_some() {
                    nothing(ui, self.filter);
                }
                for (day, groups) in days {
                    ui.heading(&day);
                    for group in groups {
                        if let Some(it) = card(ui, &group, shared.known_playlists(), &mut covers, newest) {
                            let run = group.run;
                            event = Some((it, run.job.map(|job| job.number), run.entry.cloned()));
                        }
                    }
                }
            });
        });
        shared.covers = covers;
        if let Some((event, job, entry)) = event {
            on_item(ui, shared, event, (job, entry));
        }
        // A running duration counts in seconds.
        ui.request_repaint_after(if shared.running() > 0 { Duration::from_secs(1) } else { TICK });
    }

    fn filters(&mut self, ui: &mut Ui<'_>, shared: &Shared, seen: f64) {
        let ended = |run: &Run<'_>| run.started() + duration(run);
        let runs = shared.runs();
        let news = runs.iter().filter(|run| run.matches(Filter::Failed) && ended(run) > seen).count();
        ui.segmented(&mut self.filter).small().aria_label("Show").children(|group| {
            group.item(Filter::All, "All");
            group.item(Filter::Running, "Running");
            let failed = group.item(Filter::Failed, "Failed");
            // An element is drawn when it is dropped.
            drop(if news > 0 { failed.badge(news) } else { failed });
            group.item(Filter::Timers, "From timers");
        });
    }
}

/// Does what was asked of a run, which is a `job` of this window, an `entry` of the log, or both.
fn on_item(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    event: ItemEvent,
    (job, entry): (Option<u64>, Option<Entry>),
) {
    match (event, job, entry) {
        (ItemEvent::Cancel, Some(number), _) => shared.cancel(ui, number),
        (ItemEvent::Again, _, Some(entry)) => again(ui, shared, &entry),
        (ItemEvent::Copy(text), ..) => copy(ui, &text, "Copied"),
        (ItemEvent::Remedy(command), ..) => ui.trigger(command),
        _ => {}
    }
}

/// A run with its cover; the results of the job `newest` are open.
fn card(
    ui: &mut Ui<'_>,
    group: &Group<'_>,
    playlists: &[Playlist],
    covers: &mut Covers,
    newest: Option<u64>,
) -> Option<ItemEvent> {
    let run = group.run;
    let open = run.job.is_some_and(|job| Some(job.number) == newest);
    // A job keeps its key when the log begins to know it.
    let key = (run.job.map(|job| job.number), run.entry.filter(|_| run.job.is_none()).map(|e| &e.id));
    let art = run.subject(playlists).map(|subject| match subject {
        Subject::Playlist(name) => {
            let playlist = playlists.iter().find(|playlist| playlist.name == name);
            playlist.map_or(Art::None, |playlist| covers.playlist(ui, &playlist.front, size::COVER_ROW))
        }
        Subject::Song(label) => covers.song(ui, &label, size::COVER_ROW),
    });
    ui.key(key, |ui| activity_item(ui, group, art.as_ref(), open))
}

fn again(ui: &Ui<'_>, shared: &mut Shared, entry: &Entry) {
    match (entry.again(), entry.kind) {
        // Not a job: it ends with the window.
        (Some(args), Kind::Playback) => shared.play(ui, args),
        (Some(args), _) => shared.run(ui, entry.title.clone(), args),
        (None, _) => {}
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
