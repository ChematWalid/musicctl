//! The service that counts what players play, also while the window is closed.

use std::time::{Duration, Instant};

use cpui::Ui;
use serde::Deserialize;

use super::activity::Entry;
use super::loaded::Loaded;
use super::shared::Shared;
use crate::args;

/// How often it is looked whether it has begun.
const LOOK_AGAIN: Duration = Duration::from_secs(2);

/// How it is with the service, see `TimerStatus` in `musicctl/services/timers.py`.
#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Service {
    pub enabled: bool,
    /// The user wrote it: musicctl does not change it.
    pub own: bool,
    /// Somebody counts now.
    pub running: bool,
    /// That is not the service.
    pub elsewhere: bool,
    /// Whether systemd has the service running.
    pub ok: Option<bool>,
}

impl Service {
    /// It was started, and does not count yet.
    pub fn is_starting(&self) -> bool {
        self.enabled && !self.running && self.ok == Some(true)
    }
}

#[derive(Default)]
pub struct Counting {
    pub service: Loaded<Service>,
    /// When that was looked at last while it starts.
    looked: Option<Instant>,
}

impl Counting {
    /// Reads how it is, for every frame that shows it.
    pub fn follow(&mut self, ui: &mut Ui<'_>, shared: &Shared) {
        if self.service.is_new() && !self.service.loading {
            let args = args!["timer", "status", "watch"];
            shared.read(ui, &mut self.service, |model| &mut model.counting.service, args);
        }
        let starting = self.service.value.as_ref().is_some_and(Service::is_starting);
        if !starting {
            self.looked = None;
        } else if !self.service.loading {
            if self.looked.get_or_insert_with(Instant::now).elapsed() >= LOOK_AGAIN {
                self.looked = None;
                self.service.reload();
            }
            ui.request_repaint_after(LOOK_AGAIN);
        }
    }

    /// `entry` ended: it may have turned it on or off.
    pub fn outdated(&mut self, entry: &Entry) {
        if entry.has("timer") {
            self.service.reload();
        }
    }

    pub fn switch(&mut self, ui: &Ui<'_>, shared: &mut Shared, on: bool) {
        let (action, done) = if on {
            ("enable", "What you listen to is counted from now on")
        } else {
            ("disable", "Counting is off")
        };
        shared.act_then(ui, args!["timer", action, "watch"], done, |model, _| {
            model.counting.service.reload();
        });
    }
}
