//! Closing the GUI and opening it again, for what holds only from a start on.

use std::cell::Cell;
use std::rc::Rc;

use cpui::Ui;

use super::Gui;
use crate::nav::Command;
use crate::state::window::WhenClosed;

/// Whether the program is to start again when it has ended. Shared with who starts it.
pub type Again = Rc<Cell<bool>>;

impl Gui {
    pub(super) fn restart_key(&mut self, ui: &mut Ui<'_>) {
        if ui.action(Command::Restart) {
            self.restart(ui);
        }
    }

    /// Closes the GUI as the user does, and opens it again. The music goes on, without a question.
    fn restart(&mut self, ui: &mut Ui<'_>) {
        if self.model.save_numbers_now() {
            self.leave(WhenClosed::Keep);
            self.again.set(true);
            ui.close_window();
        }
    }
}
