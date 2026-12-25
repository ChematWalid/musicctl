//! Which version this is, and whether there is a newer one.

use cpui::accesskit::Role;
use cpui::{IconName, Ui};

use super::activity::cancel_button;
use super::problem::problem_with_help;
use crate::state::jobs::Job;
use crate::state::problem::Problem;
use crate::state::updates::{AT_THE_END, Update};
use crate::text::{ago, date, now, unix_time};
use crate::theme::space;

pub struct UpdateState<'a> {
    /// What runs here now.
    pub version: &'a str,
    /// `None` until musicctl has said it.
    pub update: Option<&'a Update>,
    pub looking: bool,
    /// Why nobody knows, or why the last update did not work.
    pub problems: [Option<&'a Problem>; 2],
    /// It gets the files of the newer one.
    pub job: Option<&'a Job>,
    pub comes_at_the_end: bool,
}

pub enum StateEvent {
    Look,
    /// Offer the newer version.
    Offer,
    /// Show what is new in this one.
    Notes,
    Cancel,
}

impl UpdateState<'_> {
    pub fn show(&self, ui: &mut Ui<'_>) -> Option<StateEvent> {
        ui.text(format_args!("musicctl {}", self.version)).font_medium().w_fill().selectable();
        self.line(ui);
        self.problems.iter().flatten().for_each(|why| problem_with_help(ui, why));
        let cancels = self.job.is_some_and(|job| {
            ui.progress(job.fraction()).w_fill().aria_label(&job.title);
            cancel_button(ui, job)
        });
        let newer = self.update.filter(|update| update.is_newer);
        if let Some(update) = self.update.filter(|update| !update.possible && !update.why_not.is_empty()) {
            ui.alert(&update.why_not).title("musicctl cannot update itself here");
        }
        let mut event = cancels.then_some(StateEvent::Cancel);
        ui.flow().w_fill().gap(space::SMALL).children(|ui| {
            if newer.is_some_and(|update| update.possible) && ui.button("Update…").primary().clicked() {
                event = Some(StateEvent::Offer);
            }
            let look = ui.button("Check for updates").icon(IconName::Sync).outline();
            if look.disabled(self.looking).clicked() {
                event = Some(StateEvent::Look);
            }
            if ui.button("What is new in this version").outline().clicked() {
                event = Some(StateEvent::Notes);
            }
        });
        event
    }

    /// One line in all cases, so that nothing moves.
    fn line(&self, ui: &mut Ui<'_>) {
        let text = self.words();
        ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
            if self.looking {
                ui.spinner();
            }
            ui.text(&text).muted().w_fill().aria_role(Role::Status).aria_label(&text);
        });
    }

    fn words(&self) -> String {
        if self.looking {
            return "Looking for a newer version…".to_owned();
        }
        let Some(update) = self.update else {
            return "Not looked for a newer version yet.".to_owned();
        };
        let newest = &update.newest;
        let when = unix_time(&update.checked).map(|at| ago(now() - at).unwrap_or_else(|| date(at)));
        match when {
            _ if self.job.is_some() => format!("Downloading musicctl {newest}…"),
            _ if update.is_newer && update.skipped => {
                format!("musicctl {newest} is available. You skipped it.")
            }
            _ if self.comes_at_the_end => {
                format!("musicctl {newest} is ready. {AT_THE_END}")
            }
            _ if update.is_newer && update.ready && update.possible => {
                format!("musicctl {newest} is ready. “Update…” restarts the GUI.")
            }
            _ if update.is_newer => format!("musicctl {newest} is available."),
            None => "Not looked for a newer version yet.".to_owned(),
            Some(when) => format!("This is the newest version. Last checked: {when}."),
        }
    }
}
