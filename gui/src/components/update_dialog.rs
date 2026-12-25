//! The question whether to put a newer version in place.

use cpui::Ui;
use cpui::accesskit::Role;

use super::activity::calling_off;
use super::notes_box::{WHAT_IS_NEW, day, notes_box};
use super::own_keys::take_keys;
use super::problem::explained;
use crate::state::jobs::Job;
use crate::state::problem::Problem;
use crate::state::updates::{UPDATE, Update};
use crate::text::bytes;
use crate::theme::{size, space};

pub enum UpdateEvent {
    /// Get it, and put it in place.
    Begin,
    Later,
    Skip,
    /// Stop what is under way.
    Cancel,
}

/// How far it is.
#[derive(Clone, Copy)]
pub enum Step<'a> {
    /// The user has to decide.
    Asks,
    /// Its files are on their way.
    Gets(Option<&'a Job>),
    /// It is put in place once nothing else runs.
    Waits,
}

pub struct UpdateView<'a> {
    pub update: &'a Update,
    pub step: Step<'a>,
    /// Why the last try did not work.
    pub problem: Option<&'a Problem>,
    /// What has to end first.
    pub running: Option<&'a str>,
    /// What the user typed and would lose; may be empty.
    pub unsaved: &'a str,
}

impl UpdateView<'_> {
    /// Open after `ui.open_dialog(UPDATE)`.
    pub fn show(&self, ui: &mut Ui<'_>) -> Option<UpdateEvent> {
        let Update { newest, notes, .. } = self.update;
        ui.dialog(UPDATE)
            .title(format_args!("musicctl {newest} is available"))
            .children(|ui| {
                take_keys();
                ui.text(self.facts()).muted().text_sm().w_fill();
                let hint = if self.has_hindrance() { size::NOTES_HINT } else { 0.0 };
                let around = size::AROUND_NOTES + size::NOTES_FOLD + hint;
                ui.key(newest, |ui| {
                    ui.collapsible(WHAT_IS_NEW).children(|ui| {
                        notes_box(ui, notes, around);
                    });
                });
                self.hindrances(ui);
                match self.step {
                    Step::Asks => self.choices(ui),
                    Step::Gets(job) => self.progress(ui, job),
                    Step::Waits => self.waits(ui),
                }
            })
            .flatten()
    }

    fn facts(&self) -> String {
        let Update { published, size, installed, .. } = self.update;
        let size = if *size > 0 { bytes(*size) } else { String::new() };
        let facts = [day(published), size, format!("You have {installed}")];
        facts.into_iter().filter(|fact| !fact.is_empty()).collect::<Vec<_>>().join(" · ")
    }

    fn has_hindrance(&self) -> bool {
        let is_told = self.running.is_some() || self.problem.is_some() || !self.unsaved.is_empty();
        is_told || !self.update.possible
    }

    fn hindrances(&self, ui: &mut Ui<'_>) {
        let Update { possible, why_not, .. } = self.update;
        if let Some(why) = self.problem {
            explained(ui, why);
        }
        if !possible {
            ui.alert(why_not).warning().title("musicctl cannot update itself here");
            return;
        }
        if !self.unsaved.is_empty() {
            ui.alert(format_args!("An update closes the GUI, and this is lost: {}.", self.unsaved)).warning();
        }
        if let Some(running) = self.running.filter(|_| matches!(self.step, Step::Asks)) {
            let text = format!("“{running}” still runs. The update can wait until that has ended.");
            ui.text(text).w_fill();
        }
    }

    fn choices(&self, ui: &mut Ui<'_>) -> Option<UpdateEvent> {
        let Update { skipped, possible, .. } = self.update;
        if *possible {
            let about = "The GUI closes and opens again. Music that plays goes on.";
            ui.text(about).muted().text_sm().w_fill();
        }
        let mut event = None;
        ui.flow().w_fill().gap(space::SMALL).justify_end().children(|ui| {
            if !skipped && ui.button("Skip this version").ghost().clicked() {
                event = Some(UpdateEvent::Skip);
            }
            if ui.button("Later").outline().clicked() {
                event = Some(UpdateEvent::Later);
            }
            let begin = match (self.running, self.problem) {
                (Some(_), _) => "Update after that",
                (None, Some(_)) => "Try again",
                (None, None) => "Update now",
            };
            if *possible && ui.button(begin).primary().clicked() {
                event = Some(UpdateEvent::Begin);
            }
        });
        event
    }

    fn progress(&self, ui: &mut Ui<'_>, job: Option<&Job>) -> Option<UpdateEvent> {
        let fraction = job.and_then(Job::fraction);
        let how_far = fraction.map(|part| format!(" {:.0} %", part * 100.0)).unwrap_or_default();
        ui.text(format_args!("Downloading…{how_far}")).tabular_nums(true).w_fill();
        ui.progress(fraction).w_fill().aria_label("Download of the new version");
        let (asked, can) = (job.is_some_and(|job| job.cancelled), job.is_some_and(Job::can_cancel));
        let about = "Close this to go on working. A message says when the new version is ready.";
        under_way(ui, about, asked, can || asked)
    }

    fn waits(&self, ui: &mut Ui<'_>) -> Option<UpdateEvent> {
        let text = match self.running {
            Some(running) => format!("The new version is here. The GUI restarts when “{running}” has ended."),
            None => "The GUI restarts…".to_owned(),
        };
        ui.text(&text).w_fill().aria_role(Role::Status).aria_label(&text);
        let about = "Close this to go on working. A message then offers the restart.";
        under_way(ui, about, false, true)
    }
}

/// The buttons while something is done. Whoever goes on working is asked before the GUI closes.
fn under_way(ui: &mut Ui<'_>, about: &str, asked: bool, can: bool) -> Option<UpdateEvent> {
    ui.text(about).muted().text_sm().w_fill();
    let mut event = None;
    ui.flow().w_fill().gap(space::SMALL).justify_end().children(|ui| {
        if calling_off(ui, asked).disabled(asked || !can).clicked() {
            event = Some(UpdateEvent::Cancel);
        }
        if ui.button("Go on working").small().outline().clicked() {
            event = Some(UpdateEvent::Later);
        }
    });
    event
}
