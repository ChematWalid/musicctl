//! Closing the GUI and opening it again, for a font or an update, which hold only from a start on.

use std::cell::Cell;
use std::rc::Rc;

use cpui::Ui;

use super::Gui;
use crate::components::restart_line::loses;
use crate::nav::Command;
use crate::state::problem::Problem;
use crate::state::window::WhenClosed;

/// Whether the program is to start again when it has ended. Shared with who starts it.
pub type Again = Rc<Cell<bool>>;

impl Gui {
    /// "Restart now" for a font. That for an update asks the same in its dialog.
    pub(super) fn restart_key(&mut self, ui: &mut Ui<'_>) {
        if ui.action(Command::Restart) {
            self.ask_to_restart(ui);
        }
        if std::mem::take(&mut self.window.restarts) {
            let again = |gui: &Gui| {
                gui.again.set(true);
                Ok(())
            };
            if let Some(why) = self.restart(ui, again) {
                self.shared.error = Some(why);
            }
        }
    }

    /// Asks only if something is lost by it.
    fn ask_to_restart(&mut self, ui: &mut Ui<'_>) {
        let typed = self.unsaved();
        let typed = (!typed.is_empty()).then(|| loses(&typed.join(", ")));
        let text: Vec<_> = typed.into_iter().chain(self.work_that_ends()).collect();
        if text.is_empty() {
            self.window.restarts = true;
            return;
        }
        self.shared.ask(ui, "Restart the GUI now?", text.join(" "), "Restart anyway", |model, _| {
            model.shared.jobs.give_up();
            model.window.restarts = true;
        });
    }

    /// Closes the GUI once `opens` has seen to it that it is opened again. Music that plays goes on. Returns why the
    /// GUI stays open.
    pub(super) fn restart(
        &mut self,
        ui: &mut Ui<'_>,
        opens: impl FnOnce(&Gui) -> Result<(), String>,
    ) -> Option<Problem> {
        if !self.model.save_numbers_now() {
            return self.model.shared.error.take();
        }
        if let Err(why) = opens(self) {
            return Some(why.into());
        }
        self.leave(WhenClosed::Keep);
        ui.close_window();
        None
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
}
