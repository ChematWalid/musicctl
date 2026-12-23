//! How far musicctl is with the files of the library, which it reads before it can answer for the first time.

use std::time::Duration;

use cpui::Ui;

/// Without news for so long, the reading is over: nothing says that it ended.
const SILENCE: Duration = Duration::from_secs(5);

/// Files that were read, of all.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Progress {
    pub done: u64,
    pub total: u64,
}

#[derive(Default)]
pub struct Reading {
    /// What was heard last, and when.
    heard: Option<(Progress, Duration)>,
}

impl Reading {
    pub fn hear(&mut self, now: Duration, progress: Progress) {
        self.heard = Some((progress, now));
    }

    /// Something that needs the whole library was answered.
    pub fn over(&mut self) {
        self.heard = None;
    }

    /// How far it is, while it goes on.
    pub fn now(&self, ui: &mut Ui<'_>) -> Option<Progress> {
        let (progress, at) = self.heard?;
        let left = SILENCE.checked_sub(ui.elapsed().saturating_sub(at)).filter(|left| !left.is_zero())?;
        ui.request_repaint_after(left);
        Some(progress)
    }
}
