//! What is said about the look of the GUI on every page, and the way back from one that nobody can read.

use cpui::{Shortcut, Ui};

use super::Gui;
use crate::components::look_notice::{LookEvent, look_problem, unreadable_notice};
use crate::nav::{Command, Page, USUAL_LOOK};

impl Gui {
    /// The key for the usual look, and the button of the message about colours. On every page, also while somebody
    /// types or a dialog is open, where the toolkit has no commands.
    pub(super) fn look_keys(&mut self, ui: &Ui<'_>) {
        let pressed = Shortcut::parse(USUAL_LOOK).is_some_and(|key| ui.shortcut_pressed(key));
        if pressed || ui.action(Command::UsualLook) {
            self.model.use_present_look(ui);
        }
        if ui.action(Command::KeepColours) {
            self.model.keep_colours(ui, true);
        }
    }

    /// Above the player bar, so that nothing on the page moves when it comes. While a button is held it stays as it is.
    pub(super) fn look_notice(&mut self, ui: &mut Ui<'_>) {
        let was = ui.local("look-notice", || false);
        let (busy, problem) = (self.shared.editing, self.window.state.look.problem.clone());
        let pairs = self.model.unreadable();
        let is = if ui.input().down { was && !pairs.is_empty() } else { !pairs.is_empty() };
        let event = if !problem.is_empty() {
            look_problem(ui, &problem, busy)
        } else if is {
            unreadable_notice(ui, pairs, busy)
        } else {
            None
        };
        ui.local_mut("look-notice", || false, |kept| *kept = is);
        if let Some(event) = event {
            self.on_look(ui, event);
        }
    }

    fn on_look(&mut self, ui: &mut Ui<'_>, event: LookEvent) {
        match event {
            LookEvent::Correct => self.model.keep_colours(ui, false),
            LookEvent::Usual => self.model.use_present_look(ui),
            LookEvent::Leave => self.model.note_colours(),
            LookEvent::Folder => {
                let folder = self.themes.list.value.as_ref().map(|list| list.folder.clone());
                self.shared.open_folder(ui, folder.unwrap_or_default());
            }
            LookEvent::Choose => {
                self.page = Page::Settings;
                self.settings.show_look();
            }
        }
    }
}
