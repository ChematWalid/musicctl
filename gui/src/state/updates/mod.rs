//! Newer versions of musicctl: whether there is one, its files, and when it can be put in place.

mod calls;
mod welcome;

pub use self::calls::AT_THE_END;

use std::time::Duration;

use serde::Deserialize;

use self::welcome::Welcome;

use super::activity::RunState;
use super::loaded::Loaded;
use super::problem::Problem;
use super::shared::Shared;

/// Id of the dialog, and the key of the messages.
pub const UPDATE: &str = "update";
/// Id of the dialog about the version that runs.
pub const RELEASE: &str = "release";
/// The setting that says what musicctl does by itself.
pub const MODE: &str = "update.mode";

/// How musicctl learns of newer versions.
#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    /// Looks once a day, and asks.
    #[default]
    Ask,
    /// Gets it, and puts it in place when the GUI closes.
    Auto,
    /// Only looks when somebody wants it.
    #[serde(other)]
    Off,
}

/// What `musicctl update check` says.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Update {
    pub installed: String,
    pub newest: String,
    pub is_newer: bool,
    /// The user does not want this version.
    pub skipped: bool,
    pub notes: String,
    pub published: String,
    /// The same of the version that runs, also when a newer one is known.
    installed_notes: String,
    installed_published: String,
    pub size: u64,
    /// Its files are here and checked.
    pub ready: bool,
    pub possible: bool,
    /// Why it is not possible, and what to do.
    pub why_not: String,
    /// When GitHub was asked last; empty for never.
    pub checked: String,
    looked: bool,
    pub mode: Mode,
    /// Why the last update did not work, until that is told.
    failed: String,
}

/// What is written about a version.
pub struct Release<'a> {
    pub version: &'a str,
    pub published: &'a str,
    pub notes: &'a str,
}

/// Why musicctl is asked for the newest version.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Look {
    /// It asks GitHub once a day, if the user allows that.
    WhenDue,
    ByHand,
    /// To say what is new in the version that runs.
    ForNotes,
}

#[derive(Default)]
pub struct Updates {
    pub now: Loaded<Update>,
    /// When to look the next time.
    due: Option<Duration>,
    /// The number of the job that gets the files.
    getting: Option<u64>,
    /// The user waits for it in the dialog.
    pub wanted: bool,
    /// Whether to say that it is ready, once nothing else runs.
    tells: bool,
    /// Why the last try did not work.
    pub problem: Option<Problem>,
    /// The version that musicctl tried to get by itself.
    tried: String,
    /// What is new was not shown yet.
    welcome: Option<Welcome>,
    /// The dialog about this version came by itself, after an update.
    pub is_first_start: bool,
}

impl Update {
    /// Whether musicctl gets it and puts it in place by itself.
    fn comes_by_itself(&self) -> bool {
        self.mode == Mode::Auto && self.is_newer && !self.skipped && self.possible
    }
}

impl Updates {
    /// The number of the job that gets the files, while it runs.
    pub fn getting(&self) -> Option<u64> {
        self.getting
    }

    /// Whether it is put in place when the GUI closes.
    pub fn comes_at_the_end(&self) -> bool {
        self.now.value.as_ref().is_some_and(|update| update.ready && update.comes_by_itself())
    }

    /// Whether the files are here.
    pub fn is_ready(&self) -> bool {
        self.getting.is_none()
            && self.now.value.as_ref().is_some_and(|update| update.is_newer && update.ready)
    }

    /// Looks at once: something about it changed.
    pub fn look_again(&mut self) {
        self.due = Some(Duration::ZERO);
    }
}

impl Shared {
    /// Starts a command that goes on when the GUI is gone.
    pub fn start_apart(&self, args: &[String]) -> Result<(), String> {
        self.client.start_apart(args)
    }

    /// What an update has to wait for, by its name: work of any place, or a change.
    pub fn at_work(&self, but: Option<u64>) -> Option<String> {
        let own = self.jobs.all().iter().filter(|job| job.result.is_none() && Some(job.number) != but);
        let elsewhere = self.activity.value.iter().flatten();
        let elsewhere = elsewhere.filter(|entry| entry.state == RunState::Running && entry.origin != "gui");
        let mut titles = own.map(|job| &job.title).chain(elsewhere.map(|entry| &entry.title));
        titles.next().cloned().or_else(|| self.editing.then(|| "A change".to_owned()))
    }
}
