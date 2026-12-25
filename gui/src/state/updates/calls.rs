//! What is asked of `musicctl update`, and what is said about the answers.

use std::time::Duration;

use cpui::Ui;

use super::{Look, MODE, UPDATE, Update};
use crate::args;
use crate::nav::{Command, Page};
use crate::state::jobs::CANCELLED;
use crate::state::loaded::{Answer, answer};
use crate::state::message::{close_message, message};
use crate::state::model::Model;
use crate::text::now;

/// The start of the GUI has enough to do.
const FIRST_LOOK: Duration = Duration::from_secs(5);
/// How often musicctl is asked whether it is time to look: it looks once a day.
const NEXT_LOOK: Duration = Duration::from_secs(60 * 60);
/// For so many seconds nobody is told of the same version again.
const DAY: f64 = 24.0 * 60.0 * 60.0;
pub const AT_THE_END: &str = "It is put in place when you close the GUI and no music plays.";

impl Model {
    /// Looks when it is time, gets what comes by itself, and says when it is ready. For every frame.
    ///
    /// The page of updates says that too, so the message waits until somebody leaves it.
    pub fn follow_updates(&mut self, ui: &mut Ui<'_>) {
        self.follow_welcome(ui);
        self.look_when_due(ui);
        self.get_by_itself(ui);
        let updates = &mut self.updates;
        if updates.wanted && !ui.is_dialog_open(UPDATE) {
            (updates.wanted, updates.tells) = (false, true);
        }
        let may_tell = updates.tells && updates.is_ready() && self.shared.at_work(None).is_none();
        if may_tell && !self.shows_updates() {
            self.updates.tells = false;
            self.tell_ready(ui);
        }
    }

    fn look_when_due(&mut self, ui: &mut Ui<'_>) {
        let time = ui.elapsed();
        let due = *self.updates.due.get_or_insert(time + FIRST_LOOK);
        if due > time {
            ui.request_repaint_after(due - time);
        } else if !self.updates.now.loading && self.shared.offline.is_none() {
            self.updates.due = Some(time + NEXT_LOOK);
            self.look_for_update(ui, Look::WhenDue);
        }
    }

    /// Asks which version is the newest.
    ///
    /// What was known before stays when there is no answer. Nobody is told why there are no notes after an update.
    pub fn look_for_update(&mut self, ui: &Ui<'_>, look: Look) {
        let mut args = args!["update", "check"];
        args.extend((look == Look::WhenDue).then(|| "--if-due".into()));
        let request = self.updates.now.begin();
        self.shared.call(
            ui,
            move |client| answer::<Update>(client.command(&args)),
            move |model, ui, given| {
                let slot = &mut model.updates.now;
                let has_news = given.value.is_some() && slot.is_latest(request);
                let value = given.value.or_else(|| slot.value.clone());
                let error = given.error.filter(|_| look != Look::ForNotes);
                slot.finish(request, Answer { value, error, ..given });
                if has_news {
                    model.hear_of_update(ui, look == Look::ByHand);
                }
            },
        );
    }

    fn hear_of_update(&mut self, ui: &mut Ui<'_>, by_hand: bool) {
        let Some(update) = &mut self.updates.now.value else { return };
        let failed = std::mem::take(&mut update.failed);
        let update = update.clone();
        if update.looked {
            self.updates.tried.clear();
        }
        if !failed.is_empty() {
            self.tell_failure(ui, &update, failed);
        } else if by_hand || self.shows_updates() {
            self.note_told(&update.newest);
        } else if update.is_newer && !update.skipped && !self.is_told(&update.newest) {
            if !update.comes_by_itself() {
                self.note_told(&update.newest);
                let toast = message(ui, format_args!("musicctl {} is available", update.newest));
                toast.action("See", Command::SeeUpdate).key(UPDATE).persistent();
            }
            self.updates.tells = update.comes_by_itself();
        }
    }

    /// Whether the page says it already.
    fn shows_updates(&self) -> bool {
        let group = self.shared.options.value.as_ref().and_then(|options| options.group_with(MODE));
        self.page == Page::Settings && group.is_some_and(|group| group.name == self.settings.shown.group)
    }

    fn is_told(&self, version: &str) -> bool {
        let told = self.window.state.update_told.as_ref();
        told.is_some_and(|(known, at)| known == version && now() - at < DAY)
    }

    fn note_told(&mut self, version: &str) {
        self.window.state.update_told = Some((version.to_owned(), now()));
    }

    fn tell_ready(&mut self, ui: &mut Ui<'_>) {
        let Some(update) = self.updates.now.value.clone() else { return };
        self.note_told(&update.newest);
        let what = if update.comes_by_itself() {
            AT_THE_END
        } else {
            "The GUI closes, and opens again as the new version."
        };
        let toast = message(ui, format_args!("musicctl {} is ready", update.newest)).success();
        toast.description(what).action("Restart now", Command::RestartForUpdate).key(UPDATE).persistent();
    }

    /// musicctl forgets the failure once it is told.
    fn tell_failure(&mut self, ui: &mut Ui<'_>, update: &Update, why: String) {
        self.note_told(&update.newest);
        if !self.shows_updates() {
            let toast = message(ui, "musicctl was not updated").danger().key(UPDATE).persistent();
            let toast =
                toast.description(format_args!("{why}\nYou still have musicctl {}.", update.installed));
            let can = update.is_newer && update.possible;
            drop(if can { toast.action("Try again", Command::UpdateAgain) } else { toast });
        }
        self.updates.problem = Some(why.into());
        self.shared.call(
            ui,
            |client| client.command(&args!["update", "seen"])?.worked().map(drop),
            |model, _, seen| model.shared.error = seen.err().or(model.shared.error.take()),
        );
    }

    fn get_by_itself(&mut self, ui: &Ui<'_>) {
        let updates = &mut self.updates;
        let Some(update) = updates.now.value.as_ref().filter(|it| it.comes_by_itself() && !it.ready) else {
            return;
        };
        if updates.getting.is_none() && updates.tried != update.newest {
            updates.tried.clone_from(&update.newest);
            self.get_update(ui);
            self.updates.getting.into_iter().for_each(|job| self.shared.jobs.began_by_itself(job));
        }
    }

    /// The user wants the new version now: gets it if it is not here. The GUI does the rest while the dialog is open.
    pub fn begin_update(&mut self, ui: &Ui<'_>) {
        (self.updates.wanted, self.updates.problem) = (true, None);
        if self.updates.getting.is_none() && !self.updates.is_ready() {
            self.get_update(ui);
        }
    }

    fn get_update(&mut self, ui: &Ui<'_>) {
        let Some(update) = &self.updates.now.value else { return };
        let title = format!("Download musicctl {}", update.newest);
        self.updates.problem = None;
        let job = self.shared.start(ui, title, args!["update", "get"], |model, ui, result| {
            let is_on_page = model.shows_updates();
            let updates = &mut model.updates;
            updates.getting = None;
            let was_cancelled = result.as_ref().is_err_and(|why| why == CANCELLED);
            let Answer { value, error, .. } = answer::<Update>(result);
            if let Some(got) = value.filter(|got| got.ready && error.is_none()) {
                updates.now.value = Some(got);
                updates.tells = !updates.wanted;
                return;
            }
            let in_sight = std::mem::take(&mut updates.wanted);
            updates.tells = false;
            if was_cancelled {
                return;
            }
            let why = error.unwrap_or_else(|| "The files did not come.".into());
            if !in_sight && !is_on_page {
                let toast = message(ui, "The new musicctl was not downloaded").warning();
                let toast = toast.description(&why.text).action("Try again", Command::UpdateAgain);
                toast.key(UPDATE).persistent();
            }
            updates.problem = Some(why);
        });
        self.updates.getting = Some(job);
    }

    /// Does not want it any more. What was downloaded stays for another time.
    pub fn cancel_update(&mut self, ui: &Ui<'_>) {
        self.updates.wanted = false;
        self.updates.getting.into_iter().for_each(|job| self.shared.cancel(ui, job));
    }

    /// Does not want to hear of this version again.
    pub fn skip_update(&mut self, ui: &mut Ui<'_>) {
        let Some(update) = &self.updates.now.value else { return };
        let (version, done) = (update.newest.clone(), format!("Skipped musicctl {}", update.newest));
        close_message(ui, UPDATE);
        self.shared.act_then(ui, args!["update", "skip", version], done, |model, ui| {
            model.look_for_update(ui, Look::WhenDue);
        });
    }
}
