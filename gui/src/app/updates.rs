//! The dialog about a newer version, and closing the GUI for it.

use cpui::Ui;

use super::Gui;
use crate::args;
use crate::components::release_dialog::{ReleaseEvent, release_dialog};
use crate::components::update_dialog::{Step, UpdateEvent, UpdateView};
use crate::nav::Command;
use crate::state::message::close_message;
use crate::state::model::Model;
use crate::state::news::page;
use crate::state::updates::{RELEASE, UPDATE};
use crate::state::window::WhenClosed;

impl Gui {
    /// Where the buttons of messages about updates lead.
    pub(super) fn follow_update_buttons(&mut self, ui: &mut Ui<'_>) {
        let (sees, again) = (ui.action(Command::SeeUpdate), ui.action(Command::UpdateAgain));
        let restarts = ui.action(Command::RestartForUpdate);
        if !(sees || again || restarts) {
            return;
        }
        close_message(ui, UPDATE);
        ui.open_dialog(UPDATE);
        if !sees && self.unsaved().is_empty() {
            self.model.begin_update(ui);
        }
    }

    /// For every frame: the dialog, and the restart once everything is ready for it.
    pub(super) fn updates(&mut self, ui: &mut Ui<'_>) {
        self.model.follow_updates(ui);
        self.release_dialog(ui);
        if ui.is_dialog_open(UPDATE) {
            self.take_error();
            self.update_dialog(ui);
        }
        let updates = &self.model.updates;
        if updates.wanted && updates.is_ready() && self.shared.at_work(None).is_none() {
            self.restart(ui);
        }
    }

    /// What the user did just before did not work: a message about it would wait behind the dialog, and be lost with the
    /// restart.
    fn take_error(&mut self) {
        let Model { shared, updates, .. } = &mut self.model;
        if let Some(why) = shared.error.take() {
            (updates.problem, updates.wanted) = (Some(why), false);
        }
    }

    fn release_dialog(&mut self, ui: &mut Ui<'_>) {
        let updates = &self.model.updates;
        let Some(release) = updates.release() else { return };
        match release_dialog(ui, &release, updates.is_first_start) {
            Some(ReleaseEvent::Close) => ui.close_dialog(RELEASE),
            Some(ReleaseEvent::Read) => self.shared.open_url(ui, page()),
            None => {}
        }
    }

    fn update_dialog(&mut self, ui: &mut Ui<'_>) {
        let updates = &self.model.updates;
        let Some(update) = updates.now.value.as_ref().filter(|update| update.is_newer) else {
            ui.close_dialog(UPDATE);
            return;
        };
        let shared = &self.model.shared;
        let step = match updates.getting() {
            Some(job) if updates.wanted || shared.jobs.get(job).is_some_and(|job| job.cancelled) => {
                Step::Gets(shared.jobs.get(job))
            }
            _ if updates.wanted => Step::Waits,
            _ => Step::Asks,
        };
        let running = shared.at_work(updates.getting());
        let unsaved = self.unsaved().join(", ");
        let problem = updates.problem.as_ref();
        let view = UpdateView { update, step, problem, running: running.as_deref(), unsaved: &unsaved };
        match view.show(ui) {
            Some(UpdateEvent::Begin) => self.model.begin_update(ui),
            Some(UpdateEvent::Later) => ui.close_dialog(UPDATE),
            Some(UpdateEvent::Skip) => {
                self.model.skip_update(ui);
                ui.close_dialog(UPDATE);
            }
            Some(UpdateEvent::Cancel) => self.model.cancel_update(ui),
            None => {}
        }
    }

    /// What was typed and is not there after a restart.
    pub(super) fn unsaved(&self) -> Vec<String> {
        let rule = self.smart_draft_name();
        let typed = [
            (self.services.has_links(), "the links in “Sync and services”"),
            (self.query.is_typed(&self.model.query.asked), "the query"),
            (self.discover.has_song(), "the song in “Add a song”"),
            (!self.model.settings.drafts.texts.is_empty(), "what is typed in Settings"),
        ];
        let typed = typed.into_iter().filter(|(is_there, _)| *is_there).map(|(_, name)| name.to_owned());
        rule.into_iter().chain(typed).collect()
    }

    fn smart_draft_name(&self) -> Option<String> {
        let draft = self.model.smart.draft.as_ref().filter(|draft| draft.is_changed())?;
        Some(if draft.is_new {
            "the new smart playlist".to_owned()
        } else {
            format!("the changes of “{}”", draft.began_as())
        })
    }

    /// Closes the GUI for the update, which opens it again. Music that plays goes on.
    fn restart(&mut self, ui: &mut Ui<'_>) {
        self.model.updates.wanted = false;
        let pid = std::process::id().to_string();
        let install = args!["update", "install", "--after", pid, "--open-gui"];
        if !self.model.save_numbers_now() {
            self.model.updates.problem = self.model.shared.error.take();
        } else if let Err(why) = self.model.shared.start_apart(&install) {
            self.model.updates.problem = Some(why.into());
        } else {
            self.leave(WhenClosed::Keep);
            ui.close_window();
        }
    }

    /// Puts in place what came by itself or is wanted, once the GUI is closed. What does not begin is offered at
    /// the next start.
    pub(super) fn update_at_the_end(&self) {
        let updates = &self.model.updates;
        let mut install = args!["update", "install", "--after", std::process::id().to_string()];
        if updates.comes_at_the_end() {
            install.push("--if-idle".into());
        } else if !(updates.wanted && updates.is_ready()) {
            return;
        }
        if let Err(why) = self.model.shared.start_apart(&install) {
            eprintln!("musicctl-gui: the update was not begun: {why}");
        }
    }
}
