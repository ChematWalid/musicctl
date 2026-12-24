//! Messages about what failed, beside what the page says itself.

use cpui::Ui;

use super::Gui;
use crate::components::problem::take_told;
use crate::state::controls::PLAYER;
use crate::state::message::message;

impl Gui {
    /// Says why the last action failed: over the page where that was and only there, unless the page says the same.
    pub(super) fn error(&mut self, ui: &mut Ui<'_>) {
        let told = take_told();
        if told.contains(&self.error_text) {
            self.error.close(ui);
        }
        if told.contains(&self.shared.controls.error) {
            ui.close_toast(PLAYER);
            self.shared.controls.error.clear();
        }
        if let Some(error) = self.shared.error.take().filter(|error| !told.contains(&error.text)) {
            let key = self.error.next(ui, self.page);
            let toast =
                message(ui, "That did not work").danger().description(&error.text).key(key).persistent();
            if let Some((name, command)) = self.shared.remedy(error.action) {
                toast.action(name, command);
            }
            self.error_text = error.text;
        }
        self.error.keep_to(ui, self.page);
        self.model.shared.problem.keep_to(ui, self.model.page);
    }
}
