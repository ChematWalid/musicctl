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
    #[serde(default)]
    pub kind: Kind,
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

    /// The command line that does it again; `None` if that cannot be done, or might do something
    /// else than it did then: the positions in a playlist may be others by now.
    pub fn again(&self) -> Option<Vec<String>> {
        let args = words(&self.command)?;
        // The server has a configuration of its own.
        let elsewhere = args.iter().any(|arg| arg == "-c" || arg.starts_with("--config"));
        let can = match self.kind {
            Kind::Change => false,
            Kind::Task => true,
            // Without it, it belongs in the terminal.
            Kind::Playback => self.command.contains("--background"),
        };
        (can && !elsewhere && self.state == RunState::Failed).then_some(args)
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

    /// Whether `other` is the same task that went the same way.
    fn repeats(&self, other: &Run<'_>) -> bool {
        let what = |run: &Run<'_>| {
            let command = run.entry.map(|entry| entry.command.clone());
            let command = command.or(run.job.map(|job| job.command.clone()));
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
pub fn by_day<'a>(runs: impl Iterator<Item = Run<'a>>, now: f64) -> Vec<(String, Vec<Group<'a>>)> {
    let mut days: Vec<(String, Vec<Group<'a>>)> = Vec::new();
    let mut offset = 0.0;
    for run in runs {
        // Of a job that is not in the log yet, the time zone is that of its neighbour.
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

impl Shared {
    pub fn read_activity(&mut self, ui: &Ui<'_>) {
        let request = self.activity.begin();
        let args = args!["activity", format!("--limit={KEEP}")];
        let work = move |client: &dyn super::client::Client| super::loaded::answer(client.command(&args));
        self.call(ui, work, move |model, _, answer: Answer<Vec<Entry>>| {
            model.shared.activity.finish(request, answer);
            model.shared.link_jobs();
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

/// The arguments in `line` of the log, the reverse of [`command_line`]; `None` if it is not complete.
fn words(line: &str) -> Option<Vec<String>> {
    if line.contains("***") || line.ends_with('…') {
        return None; // a secret was taken out, or it was too long
    }
    let mut words = Vec::new();
    let mut word: Option<String> = None;
    let mut quote = None;
    for c in line.chars() {
        match quote {
            Some(open) if c == open => quote = None,
            None if c == '\'' || c == '"' => {
                quote = Some(c);
                word.get_or_insert_default();
            }
            None if c == ' ' => words.extend(word.take()),
            _ => word.get_or_insert_default().push(c),
        }
    }
    words.extend(word);
    quote.is_none().then_some(words)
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
        assert_eq!(words(&long), None);
        let args = args!["query", "--", "from \"Don't\" | play", "a/b.mp3", ""];
        assert_eq!(words(&command_line(&args)), Some(args));
        assert_eq!(words("auth spotify --finish '***'"), None);
    }

    fn entry(at: &str, command: &str, state: RunState) -> Entry {
        let entry = serde_json::json!({"id": at, "at": at, "origin": "timer", "command": command,
            "title": command, "state": "done", "kind": "task"});
        Entry { state, ..serde_json::from_value(entry).unwrap() }
    }

    #[test]
    fn runs_are_under_their_day_and_repeated_ones_are_one() {
        use RunState::{Done, Failed, Running};
        // The day changes at midnight where the user is, not at that of UTC.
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
        assert_eq!(run("sync spotify", Kind::Task).again(), Some(args!["sync", "spotify"]));
        assert_eq!(run("playlist drop -- Mix 3", Kind::Change).again(), None);
        assert_eq!(run("-c other.toml sync", Kind::Task).again(), None);
        assert_eq!(run("play Mix", Kind::Playback).again(), None);
        assert!(run("play Mix --background", Kind::Playback).again().is_some());
        assert_eq!(entry("2026-03-02T11:00:00Z", "sync", RunState::Done).again(), None);
    }
}
