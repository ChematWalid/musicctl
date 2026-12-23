//! The recommendation playlist of each day, and the timer that makes it.

use std::collections::HashMap;
use std::time::Duration;

use cpui::{Date, Ui};
use serde::Deserialize;

use super::activity::{Entry, RunState};
use super::jobs::report;
use super::loaded::Loaded;
use super::shared::Shared;
use crate::args;

/// How often the date is looked at while the window is open.
const DATE_CHECK: Duration = Duration::from_secs(60);
const MAKE: &str = "Make today's playlist";

/// One of the playlists.
#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Day {
    /// Of the playlist.
    pub name: String,
    /// In English, as in `name`.
    pub weekday: String,
    /// `2026-12-31`.
    pub made_on: String,
    /// Which songs it is based on, in words; empty if that is not known.
    pub reason: String,
    pub tracks: usize,
    pub today: bool,
}

/// What the window does while today's playlist is missing.
#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    /// Offers to make it.
    #[default]
    Ask,
    /// Makes it.
    Auto,
    /// Offers only to turn this on.
    Off,
}

#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct Days {
    /// Today's is missing.
    due: bool,
    /// Today's was made a playlist like any other.
    saved: bool,
    /// The date on which the songs of a playlist go, for those whose songs can go.
    pub goes_on: HashMap<String, String>,
    mode: Mode,
    /// Songs in a new one.
    pub size: usize,
    /// Newest first.
    pub days: Vec<Day>,
    /// How the last one was made, by whatever started it.
    last_run: Option<Entry>,
}

#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct Timer {
    pub enabled: bool,
    /// The time of day that was chosen, `07:30`.
    pub at: Option<String>,
}

/// How it is with the playlist of today.
#[derive(Clone, Debug, PartialEq)]
pub enum Today<'a> {
    Ready(&'a Day),
    /// How many songs are done, and of how many, if this window makes it.
    Making(Option<(f64, f64)>),
    /// It would have this many songs.
    Missing(usize),
    /// Why it could not be made.
    Failed(&'a str),
    /// Nobody asked for such playlists yet. They would have this many songs.
    Off(usize),
    /// It is a playlist like any other now.
    Saved,
    /// Today is none of the chosen weekdays.
    NotToday,
}

impl Today<'_> {
    /// Whether the user can do something about it.
    pub fn is_open(&self) -> bool {
        matches!(self, Today::Missing(_) | Today::Failed(_) | Today::Off(_))
    }
}

#[derive(Default)]
pub struct Daily {
    pub days: Loaded<Days>,
    pub timer: Loaded<Timer>,
    /// The number of the job that makes today's.
    job: Option<u64>,
    /// The day it was when that was looked at last.
    date: Option<Date>,
    /// The day for which the window made one by itself, or tried to: it does so once.
    tried: Option<Date>,
    /// It is being turned on or off.
    pub switching: bool,
}

impl Daily {
    /// Reads what is not known or changed, and makes today's playlist if the user allowed that. For
    /// every frame.
    pub fn follow(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let date = Date::today();
        if self.date.replace(date).is_some_and(|before| before != date) {
            self.days.reload();
        }
        ui.request_repaint_after(DATE_CHECK);
        if self.days.is_new() && !self.days.loading {
            shared.read(ui, &mut self.days, |model| &mut model.daily.days, args!["recommend", "days"]);
        }
        if self.timer.is_new() && !self.timer.loading {
            shared.read(
                ui,
                &mut self.timer,
                |model| &mut model.daily.timer,
                args!["timer", "status", "daily"],
            );
        }
        let allowed = self.days.value.as_ref().is_some_and(|days| days.mode == Mode::Auto);
        let settled = !self.days.loading && shared.offline.is_none();
        if allowed && settled && self.tried != Some(date) && self.is_missing(shared) {
            self.tried = Some(date);
            self.make_today(ui, shared);
        }
    }

    /// `entry` ended: it may have made one, or changed the timer or the settings.
    pub fn outdated(&mut self, entry: &Entry) {
        if ["--daily", "timer", "config"].iter().any(|word| entry.has(word)) {
            self.reload();
        }
    }

    pub fn reload(&mut self) {
        self.days.reload();
        self.timer.reload();
    }

    fn is_missing(&self, shared: &Shared) -> bool {
        matches!(self.today(shared), Some(Today::Missing(_)))
    }

    /// `None` until it is known.
    pub fn today(&self, shared: &Shared) -> Option<Today<'_>> {
        if let Some(job) = self.job.and_then(|number| shared.jobs.get(number)) {
            return Some(Today::Making(job.fraction().map(|_| (job.done, job.total))));
        }
        let known = self.days.value.as_ref()?;
        if let Some(day) = known.days.iter().find(|day| day.today) {
            return Some(Today::Ready(day));
        }
        let run = known.last_run.as_ref();
        if run.is_some_and(|run| run.state == RunState::Running) {
            return Some(Today::Making(None));
        }
        let today = Date::today().to_string();
        if let Some(run) = run.filter(|run| run.state == RunState::Failed && run.at.starts_with(&today)) {
            return Some(Today::Failed(run.error.as_deref().unwrap_or("It could not be made.")));
        }
        if !known.due && known.mode != Mode::Off {
            return Some(if known.saved { Today::Saved } else { Today::NotToday });
        }
        let unused = known.days.is_empty() && run.is_none() && !self.is_on();
        Some(match known.mode {
            Mode::Off => Today::Off(known.size),
            Mode::Ask if unused => Today::Off(known.size),
            _ => Today::Missing(known.size),
        })
    }

    /// Whether one is made each day without a question.
    pub fn is_on(&self) -> bool {
        let auto = self.days.value.as_ref().is_some_and(|days| days.mode == Mode::Auto);
        auto || self.timer.value.as_ref().is_some_and(|timer| timer.enabled)
    }

    /// Downloads today's playlist, if nobody did yet.
    pub fn make_today(&mut self, ui: &Ui<'_>, shared: &mut Shared) {
        if self.job.is_some() {
            return;
        }
        let args = args!["recommend", "--daily", "--if-due"];
        self.job = Some(shared.start(ui, MAKE, args, |model, ui, result| {
            model.daily.job = None;
            model.daily.days.reload();
            model.shared.stale = true;
            report(model, ui, MAKE, result);
        }));
    }

    /// Makes one each day from now on: by a timer `at` a time of day (`None`: after midnight), and by
    /// the window when it is open and the timer did not. The first one is made now.
    pub fn turn_on(&mut self, ui: &Ui<'_>, shared: &Shared, at: Option<String>) {
        let mut timer = args!["timer", "enable", "daily"];
        timer.extend(at.map(|at| format!("--at={at}")));
        self.switch(ui, shared, "auto", timer);
    }

    pub fn turn_off(&mut self, ui: &Ui<'_>, shared: &Shared) {
        self.switch(ui, shared, "off", args!["timer", "disable", "daily"]);
    }

    fn switch(&mut self, ui: &Ui<'_>, shared: &Shared, mode: &str, timer: Vec<String>) {
        self.switching = true;
        // A string of JSON is also one of TOML.
        let setting = args!["config", "set", "--", "recommend.daily", format!("{mode:?}")];
        shared.call(
            ui,
            move |client| {
                for args in [setting, timer] {
                    let envelope = client.command(&args)?;
                    if !envelope.ok {
                        return Err(envelope.message());
                    }
                }
                Ok(())
            },
            |model, _, result: Result<(), String>| {
                model.daily.switching = false;
                model.daily.reload();
                model.config_changed();
                if let Err(error) = result {
                    model.shared.error = Some(error.into());
                }
            },
        );
    }
}
