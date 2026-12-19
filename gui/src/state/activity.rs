//! What musicctl did, from every place, and which of this window's jobs that was.

use cpui::Ui;
use serde::Deserialize;

use super::jobs::Job;
use super::library::Playlist;
use super::loaded::{Answer, Loaded};
use super::pipeline::quote;
use super::shared::Shared;
use crate::args;
use crate::text::{now, unix_time};

/// Runs that are shown.
const KEEP: usize = 200;
/// Longest command line in the log (`MAX_TEXT` in `musicctl/core/activity.py`).
const MAX_COMMAND: usize = 500;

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
    pub title: String,
    /// How long it took; so far, while it runs.
    #[serde(default)]
    pub seconds: f64,
    pub state: RunState,
    #[serde(default)]
    pub error: Option<String>,
    #[serde(default)]
    pub summary: Option<String>,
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

/// What a run was about, as far as its command line tells.
#[derive(Debug, PartialEq)]
pub enum Subject<'a> {
    /// The name of a playlist.
    Playlist(&'a str),
    /// `Artist - Title`
    Song(String),
}

impl Run<'_> {
    pub fn subject<'a>(&self, playlists: &'a [Playlist]) -> Option<Subject<'a>> {
        let command = self.entry.map(|entry| &entry.command).or(self.job.map(|job| &job.command))?;
        subject(command, playlists)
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

    /// Whether it did only a part, or warned.
    pub fn has_problems(&self) -> bool {
        let result = self.job.and_then(|job| job.result.as_ref());
        self.state() == RunState::Done
            && (result.is_some_and(|it| it.error.is_some() || !it.warnings.is_empty())
                // It returned data, and an exit code that says not all of it went well.
                || self.entry.is_some_and(|entry| entry.state == RunState::Failed))
    }

    /// Whether it belongs in a list of only those in `state`; problems count as failures.
    pub fn matches(&self, state: RunState) -> bool {
        self.state() == state || (state == RunState::Failed && self.has_problems())
    }
}

impl Shared {
    pub fn read_activity(&mut self, ui: &Ui<'_>) {
        let request = self.activity.begin();
        let args = args!["activity", format!("--limit={KEEP}")];
        let work = move |client: &dyn super::client::Client| super::loaded::answer(client.command(&args));
        self.call(ui, work, move |gui, _, answer: Answer<Vec<Entry>>| {
            gui.shared.activity.finish(request, answer);
            gui.shared.link_jobs();
        });
    }

    /// Takes over what the server says about one run.
    pub fn record(&mut self, entry: Entry) {
        let activity = &mut self.activity;
        if activity.loading {
            // The answer may be older than this.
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
}

impl super::jobs::Jobs {
    /// Remembers that the first job which fits is `entry`.
    fn link(&mut self, entry: &Entry) {
        if self.list.iter().any(|job| job.entry.as_deref() == Some(&entry.id)) {
            return;
        }
        // The job starts here before the server writes that down.
        let fits = |job: &&mut Job| {
            job.entry.is_none() && job.command == entry.command && job.started <= entry.started() + 1.0
        };
        if let Some(job) = self.list.iter_mut().rev().find(fits) {
            job.entry = Some(entry.id.clone());
        }
    }
}

pub type Activity = Loaded<Vec<Entry>>;

/// `args` as the log has them: Python's `shlex.join`, on one line of limited length.
pub fn command_line(args: &[String]) -> String {
    let plain = |arg: &str| {
        !arg.is_empty() && arg.chars().all(|c| c.is_ascii_alphanumeric() || "_@%+=:,./-".contains(c))
    };
    let quoted = |arg: &String| match plain(arg) {
        true => arg.clone(),
        false => format!("'{}'", arg.replace('\'', r#"'"'"'"#)),
    };
    let line = args.iter().map(quoted).collect::<Vec<_>>().join(" ");
    let line = line.split_whitespace().collect::<Vec<_>>().join(" ");
    match line.char_indices().nth(MAX_COMMAND) {
        Some(_) => line.chars().take(MAX_COMMAND - 1).chain(['…']).collect(),
        None => line,
    }
}

/// The song that `command` adds, or the one of `playlists` that it names.
fn subject<'a>(command: &str, playlists: &'a [Playlist]) -> Option<Subject<'a>> {
    let song = command.strip_prefix("add ").and_then(|rest| rest.split_once("-- '"));
    if let Some((_, song)) = song
        && song.contains(" - ")
    {
        return Some(Subject::Song(song.trim().trim_end_matches('\'').replace(r#"'"'"'"#, "'")));
    }
    // Not the words of the command itself, such as "mix" or "list".
    let names = command.split_once(" -- ").map(|(_, names)| format!(" {names} "))?;
    let place = |list: &Playlist| {
        let argument = format!(" {} ", command_line(std::slice::from_ref(&list.name)));
        // In a query, where the last one is the one that is filled.
        names.rfind(&argument).max(names.rfind(&quote(&list.name)))
    };
    let named = playlists.iter().filter_map(|list| Some((place(list)?, list)));
    named.max_by_key(|(place, _)| *place).map(|(_, list)| Subject::Playlist(&list.name))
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

    #[test]
    fn a_command_tells_what_it_is_about() {
        let list = |name: &str| Playlist { name: name.into(), tracks: 1 };
        let lists = [list("Mix"), list("Sing Along"), list("drop")];
        let about = |command| subject(command, &lists);
        assert_eq!(about("playlist drop -- Mix 3"), Some(Subject::Playlist("Mix")));
        assert_eq!(about("undo -- 'Sing Along'"), Some(Subject::Playlist("Sing Along")));
        assert_eq!(about("add --playlist=Mix -- 'A - It'\"'\"'s'"), Some(Subject::Song("A - It's".into())));
        let filled = r#"query -- 'list -- "Mix" | add -- "Sing Along"'"#;
        assert_eq!(about(filled), Some(Subject::Playlist("Sing Along")));
        assert_eq!(about("playlist drop -- Other 1"), None);
        assert_eq!(about("sync"), None);
    }

    #[test]
    fn commands_are_written_as_in_the_log() {
        let args = args!["query", "--", "from \"Don't\"\n | play", "a/b.mp3", ""];
        assert_eq!(command_line(&args), r#"query -- 'from "Don'"'"'t" | play' a/b.mp3 ''"#);
        let long = command_line(&args!["x".repeat(600)]);
        assert_eq!((long.chars().count(), long.ends_with('…')), (500, true));
    }
}
