//! The log of what ran: read, kept up to date, and joined with this window's jobs.

use cpui::Ui;

use super::{Entry, Kind, Run, RunState};
use crate::args;
use crate::state::client::Client;
use crate::state::jobs::{Job, Jobs};
use crate::state::loaded::{Answer, answer};
use crate::state::shared::Shared;

/// Runs that are shown.
const KEEP: usize = 200;

impl Shared {
    pub fn read_activity(&mut self, ui: &Ui<'_>) {
        let request = self.activity.begin();
        let args = args!["activity", format!("--limit={KEEP}")];
        let work = move |client: &dyn Client| answer(client.command(&args));
        self.call(ui, work, move |model, _, entries: Answer<Vec<Entry>>| {
            model.shared.activity.finish(request, entries);
            model.shared.link_jobs();
        });
    }

    /// Takes over what the server says about one run.
    ///
    /// The answer that comes may be older than this, so the log is read again.
    pub fn record(&mut self, entry: Entry) {
        let activity = &mut self.activity;
        if activity.loading {
            activity.reload();
        }
        let Some(entries) = &mut activity.value else { return };
        match entries.iter_mut().find(|old| old.id == entry.id) {
            Some(old) => *old = entry,
            None => {
                let started = entry.started();
                let place = entries.iter().position(|old| old.started() <= started);
                entries.insert(place.unwrap_or(entries.len()), entry);
                entries.truncate(KEEP);
            }
        }
        self.link_jobs();
    }

    /// Finds the log's entries of this window's jobs: the log does not know their numbers.
    fn link_jobs(&mut self) {
        for entry in self.activity.value.iter().flatten().rev().filter(|entry| entry.origin == "gui") {
            self.jobs.link(entry);
        }
    }

    /// All runs, newest first.
    pub fn runs(&self) -> Vec<Run<'_>> {
        let jobs = self.jobs.all();
        let entries = self.activity.value.iter().flatten();
        let mut runs: Vec<_> = entries
            .map(|entry| {
                let job = jobs.iter().find(|job| job.entry.as_deref() == Some(&entry.id));
                Run { job, entry: Some(entry) }
            })
            .collect();
        let linked = |job: &Job| runs.iter().any(|run| run.job.is_some_and(|it| it.number == job.number));
        let others: Vec<_> = jobs.iter().filter(|job| !linked(job)).collect();
        runs.extend(others.into_iter().map(|job| Run { job: Some(job), entry: None }));
        runs.sort_by(|a, b| b.started().total_cmp(&a.started()));
        runs
    }

    /// How many run now, here or elsewhere. Short changes of this window do not count.
    pub fn running(&self) -> usize {
        let elsewhere = self.activity.value.iter().flatten();
        let elsewhere = elsewhere.filter(|entry| entry.state == RunState::Running && entry.origin != "gui");
        self.jobs.running() + elsewhere.count()
    }

    /// Whether something failed, here or elsewhere, that nobody has looked at `since` then.
    pub fn failed_since(&self, seen: f64) -> bool {
        self.activity.value.iter().flatten().any(|entry| entry.failed_since(seen))
    }
}

impl Entry {
    /// Whether it is long work that failed after `seen`, which is in seconds since 1970. What fails at once
    /// is said at once, where it was asked for.
    fn failed_since(&self, seen: f64) -> bool {
        self.kind == Kind::Task && self.state == RunState::Failed && self.started() + self.seconds > seen
    }
}

impl Jobs {
    /// Remembers that the first job which fits is `entry`.
    ///
    /// A job starts here before the server writes that down.
    fn link(&mut self, entry: &Entry) {
        if self.list.iter().any(|job| job.entry.as_deref() == Some(&entry.id)) {
            return;
        }
        let fits = |job: &&mut Job| {
            job.entry.is_none() && job.command == entry.command && job.started <= entry.started() + 1.0
        };
        if let Some(job) = self.list.iter_mut().rev().find(fits) {
            job.entry = Some(entry.id.clone());
        }
    }
}
