//! What musicctl did, from every place, and which of this window's jobs that was.

mod log;
mod subject;

use std::path::Path;

use serde::Deserialize;

pub use self::subject::Subject;
use self::subject::subject;
use super::jobs::Job;
use super::library::Playlist;
use super::loaded::Loaded;
use super::missing::not_downloaded;
use super::problem::Action;
use crate::nav::Command;
use crate::text::{now, unix_time};

pub type Activity = Loaded<Vec<Entry>>;

/// One run.
#[derive(Clone, Debug, Deserialize)]
pub struct Entry {
    pub id: String,
    /// Its start, ISO 8601.
    pub at: String,
    #[serde(default)]
    pub origin: String,
    #[serde(default)]
    pub command: String,
    /// The words of `command`; none if a secret is among them or they are too long.
    #[serde(default)]
    args: Vec<String>,
    pub title: String,
    /// How long it took; so far, while it runs.
    #[serde(default)]
    pub seconds: f64,
    pub state: RunState,
    #[serde(default)]
    pub error: Option<String>,
    /// What the error leads to.
    #[serde(default)]
    pub action: Action,
    #[serde(default)]
    pub summary: Option<String>,
    #[serde(default)]
    pub kind: Kind,
    /// Songs that went, by the playlist that they went with.
    #[serde(default)]
    pub removed: Vec<Removed>,
    /// How many songs it could not download.
    #[serde(default)]
    pub missing: usize,
}

#[derive(Clone, Debug, Deserialize, PartialEq)]
pub struct Removed {
    pub playlist: String,
    pub songs: Vec<String>,
    /// Its name in the trash.
    #[serde(default)]
    pub batch: String,
    #[serde(default)]
    pub state: Whereabouts,
}

/// Where songs that went are now.
#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Whereabouts {
    /// They can come back.
    Trash,
    /// In the library again.
    Back,
    /// Deleted for good.
    Gone,
    #[default]
    #[serde(other)]
    Unknown,
}

/// What sort of run it is, see `Entry` in `musicctl/core/activity.py`.
#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    #[default]
    Change,
    /// Long work that can be done again as it is.
    Task,
    /// Only there when it failed.
    Playback,
}

/// Which runs are shown.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Filter {
    #[default]
    All,
    Running,
    Failed,
    Timers,
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum RunState {
    Running,
    Done,
    Failed,
    Cancelled,
}

impl Entry {
    /// Seconds since 1970.
    pub fn started(&self) -> f64 {
        unix_time(&self.at).unwrap_or_default()
    }

    /// The arguments that do it again; `None` if that cannot be done, or might do something
    /// else than it did then: the positions in a playlist may be others by now.
    ///
    /// Nor one whose file is gone, or was named from another folder, and none with a config of its own, as the
    /// server has another. Playback without `--background` belongs
    /// in the terminal.
    pub fn again(&self) -> Option<&[String]> {
        let elsewhere = self.args.iter().any(|arg| arg == "-c" || arg.starts_with("--config"));
        let can = match self.kind {
            Kind::Change => false,
            Kind::Task => true,
            Kind::Playback => self.args.iter().any(|arg| arg == "--background"),
        };
        let reads = self.args.first().is_some_and(|name| name == "batch" || name == "import");
        let there = |arg: &String| Path::new(arg).is_absolute() && Path::new(arg).is_file();
        let can = can && (!reads || self.args.iter().any(there));
        (can && !elsewhere && !self.args.is_empty() && self.state == RunState::Failed).then_some(&self.args)
    }

    /// Seconds between its own clock and UTC, from "2026-01-02T03:04:05+01:00".
    fn offset(&self) -> Option<f64> {
        Some(unix_time(&format!("{}Z", self.at.get(..19)?))? - unix_time(&self.at)?)
    }

    /// Whether `word` is one of its command line.
    pub fn has(&self, word: &str) -> bool {
        self.command.split(' ').any(|it| it == word)
    }
}

/// A run as the window shows it: one of its own jobs, one from the log, or both in one.
#[derive(Clone, Copy)]
pub struct Run<'a> {
    pub job: Option<&'a Job>,
    pub entry: Option<&'a Entry>,
}

impl Run<'_> {
    pub fn subject<'a>(&self, playlists: &'a [Playlist]) -> Option<Subject<'a>> {
        subject(self.job.map(|job| &job.args).or(self.entry.map(|entry| &entry.args))?, playlists)
    }

    /// Seconds since 1970.
    pub fn started(&self) -> f64 {
        self.entry.map(Entry::started).or(self.job.map(|job| job.started)).unwrap_or_default()
    }

    pub fn state(&self) -> RunState {
        match (self.job, self.entry) {
            (Some(job), _) => job.state(),
            (None, Some(entry)) => entry.state,
            (None, None) => RunState::Done,
        }
    }

    /// Whether it did only a part. Songs that could not be downloaded are no such problem, unless the log has counted
    /// them and calls it a failure all the same: then none of them came.
    ///
    /// One that failed may have returned data, and an exit code that says not all of it went well.
    pub fn has_problems(&self) -> bool {
        let result = self.job.and_then(|job| job.result.as_ref());
        let missing = self.job.and_then(|job| job.missing.as_ref());
        let only_missing = missing.is_some_and(|missing| missing.is_all);
        self.state() == RunState::Done
            && (result.and_then(|it| it.error.as_ref()).is_some_and(|error| !error.is_hint)
                || self.entry.is_some_and(|entry| {
                    entry.state == RunState::Failed && (!only_missing || entry.missing > 0)
                }))
    }

    /// Problems count as failures.
    pub fn matches(&self, filter: Filter) -> bool {
        match filter {
            Filter::All => true,
            Filter::Running => self.state() == RunState::Running,
            Filter::Failed => self.state() == RunState::Failed || self.has_problems(),
            Filter::Timers => self.entry.is_some_and(|entry| entry.origin == "timer"),
        }
    }

    /// Why it failed.
    pub fn error(&self) -> Option<&str> {
        let own = self.job.and_then(|job| job.result.as_ref()).and_then(|result| result.error.as_deref());
        own.or(self.entry.and_then(|entry| entry.error.as_deref()))
    }

    /// What it says about songs that it could not download, and where they are listed. The log only counts them:
    /// of those of a sync, the problems of the library know which they are.
    pub fn missing(&self) -> Option<(String, Option<Command>)> {
        if let Some(missing) = self.job.and_then(|job| job.missing.as_ref()) {
            return Some((missing.in_words(), Some(missing.list())));
        }
        let entry = self.entry.filter(|entry| entry.missing > 0)?;
        Some((not_downloaded(entry.missing), entry.has("sync").then_some(Command::Problems)))
    }

    /// What the failure leads to, as the log knows it. The error of a job of this app has its own button.
    pub fn action(&self) -> Action {
        let result = self.job.and_then(|job| job.result.as_ref());
        let is_told = result.is_some_and(|result| result.error.is_some());
        self.entry.filter(|_| !is_told).map(|entry| entry.action).unwrap_or_default()
    }

    /// Whether `other` is the same task that went the same way.
    fn repeats(&self, other: &Run<'_>) -> bool {
        let what = |run: &Run<'_>| {
            let command = run.entry.map(|entry| entry.command.clone());
            let command = command.or(run.job.map(|job| job.args.join(" ")));
            (command, run.entry.map(|entry| entry.origin.clone()), run.error().map(str::to_owned))
        };
        self.state() != RunState::Running
            && self.state() == other.state()
            && self.has_problems() == other.has_problems()
            && what(self) == what(other)
    }
}

/// The same task several times in a row.
pub struct Group<'a> {
    /// The last time.
    pub run: Run<'a>,
    pub times: usize,
}

/// `runs`, newest first, under the names of their days in the time zone of the user.
///
/// The time zone of a job that is not in the log yet is that of its neighbour.
pub fn by_day<'a>(runs: impl Iterator<Item = Run<'a>>, now: f64) -> Vec<(String, Vec<Group<'a>>)> {
    let mut days: Vec<(String, Vec<Group<'a>>)> = Vec::new();
    let mut offset = 0.0;
    for run in runs {
        offset = run.entry.and_then(Entry::offset).unwrap_or(offset);
        let day = |time: f64| ((time + offset) / 86_400.0).floor();
        let date = run.entry.and_then(|entry| entry.at.get(..10));
        let name = match day(now) - day(run.started()) {
            days if days <= 0.0 => "Today",
            1.0 => "Yesterday",
            _ => date.unwrap_or("Earlier"),
        };
        if days.last().is_none_or(|(last, _)| last != name) {
            days.push((name.to_owned(), Vec::new()));
        }
        let Some((_, groups)) = days.last_mut() else { continue };
        match groups.last_mut() {
            Some(group) if group.run.repeats(&run) => group.times += 1,
            _ => groups.push(Group { run, times: 1 }),
        }
    }
    days
}

/// Seconds that `run` took, so far if it runs.
pub fn duration(run: &Run<'_>) -> f64 {
    match (run.state(), run.entry) {
        (RunState::Running, _) => (now() - run.started()).max(0.0),
        (_, Some(entry)) if entry.state != RunState::Running => entry.seconds,
        _ => run.job.map_or(0.0, |job| job.ended.unwrap_or(job.started) - job.started),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::args;

    fn entry(at: &str, command: &str, state: RunState) -> Entry {
        let entry = serde_json::json!({"id": at, "at": at, "origin": "timer", "command": command,
            "args": command.split(' ').collect::<Vec<_>>(), "title": command, "state": "done", "kind": "task"});
        Entry { state, ..serde_json::from_value(entry).unwrap() }
    }

    /// The day changes at midnight where the user is, not at that of UTC.
    #[test]
    fn runs_are_under_their_day_and_repeated_ones_are_one() {
        use RunState::{Done, Failed, Running};
        let entries = [
            entry("2026-03-02T11:00:00+02:00", "sync", Running),
            entry("2026-03-02T10:00:00+02:00", "sync", Done),
            entry("2026-03-02T09:00:00+02:00", "sync", Done),
            entry("2026-03-02T00:30:00+02:00", "sync", Failed),
            entry("2026-03-01T23:30:00+02:00", "sync", Failed),
            entry("2026-03-01T22:30:00+02:00", "backup", Failed),
            entry("2026-02-20T12:00:00+02:00", "sync", Done),
        ];
        let runs = entries.iter().map(|entry| Run { job: None, entry: Some(entry) });
        let days = by_day(runs, unix_time("2026-03-02T12:00:00+02:00").unwrap());
        let shown: Vec<_> = days
            .iter()
            .map(|(name, groups)| (name.as_str(), groups.iter().map(|group| group.times).collect::<Vec<_>>()))
            .collect();
        assert_eq!(shown, [("Today", vec![1, 2, 1]), ("Yesterday", vec![1, 1]), ("2026-02-20", vec![1])]);
    }

    #[test]
    fn only_what_means_the_same_is_done_again() {
        let run =
            |command: &str, kind| Entry { kind, ..entry("2026-03-02T11:00:00Z", command, RunState::Failed) };
        assert_eq!(run("sync spotify", Kind::Task).again(), Some(&args!["sync", "spotify"][..]));
        assert_eq!(run("playlist drop -- Mix 3", Kind::Change).again(), None);
        assert_eq!(run("-c other.toml sync", Kind::Task).again(), None);
        assert_eq!(run("play Mix", Kind::Playback).again(), None);
        assert!(run("play Mix --background", Kind::Playback).again().is_some());
        assert_eq!(entry("2026-03-02T11:00:00Z", "sync", RunState::Done).again(), None);
    }
}
