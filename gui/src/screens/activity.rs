//! What musicctl did and does, from this window, the terminal and the timers.

use std::time::Duration;

use cpui::{IconName, Ui};

use crate::components::activity::activity_item;
use crate::components::empty::empty;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::state::activity::{RunState, Subject};
use crate::state::shared::Shared;
use crate::theme::{size, space};

/// How often "2 minutes ago" is counted again.
const TICK: Duration = Duration::from_secs(10);

#[derive(Default)]
pub struct Activity {
    /// Only runs in this state.
    only: Option<RunState>,
}

impl Activity {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        header(ui, "Activity", "What musicctl did, from this app, the terminal and the timers.");
        ui.segmented(&mut self.only).small().aria_label("Show").children(|group| {
            group.item(None, "All");
            group.item(Some(RunState::Running), "Running");
            group.item(Some(RunState::Failed), "Failed");
        });
        loaded(ui, &shared.activity, |_, _| {});
        // Apart, as the runs are borrowed from the rest.
        let mut covers = std::mem::take(&mut shared.covers);
        let runs = shared.runs();
        // The results of the newest job are open at first.
        let newest = runs.iter().find_map(|run| run.job).map(|job| job.number);
        let mut cancel = None;
        ui.key(self.only.map(|state| state as u8), |ui| {
            ui.scroll().fill().pr(space::LARGE).gap(space::SMALL).children(|ui| {
                let shown = runs.iter().filter(|run| self.only.is_none_or(|state| run.matches(state)));
                let mut none = true;
                for run in shown {
                    none = false;
                    let open = run.job.is_some_and(|job| Some(job.number) == newest);
                    // A job keeps its key when the log begins to know it.
                    let key = (
                        run.job.map(|job| job.number),
                        run.entry.filter(|_| run.job.is_none()).map(|e| &e.id),
                    );
                    let art = run.subject(shared.known_playlists()).map(|subject| match subject {
                        Subject::Playlist(name) => covers.playlist(ui, name, size::COVER_ROW),
                        Subject::Song(label) => covers.song(ui, &label, size::COVER_ROW),
                    });
                    if ui.key(key, |ui| activity_item(ui, run, art.as_ref(), open)) {
                        cancel = run.job.map(|job| job.number);
                    }
                }
                if none && shared.activity.value.is_some() {
                    let about = "Syncs, downloads and changes appear here with their results.";
                    match self.only {
                        None => empty(ui, IconName::Clock, "Nothing has run yet", about),
                        Some(RunState::Running) => empty(ui, IconName::Clock, "Nothing runs now", ""),
                        Some(_) => empty(ui, IconName::Success, "Nothing failed", ""),
                    }
                }
            });
        });
        shared.covers = covers;
        if let Some(number) = cancel {
            shared.cancel(ui, number);
        }
        // A running duration counts in seconds.
        ui.request_repaint_after(if shared.running() > 0 { Duration::from_secs(1) } else { TICK });
    }
}
