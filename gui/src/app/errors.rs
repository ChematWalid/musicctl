//! Messages about what failed, beside what the page says itself.

use cpui::Ui;

use super::Gui;
use crate::components::problem::take_told;
use crate::state::controls::PLAYER;
use crate::state::message::{close_message, message};
use crate::state::problem::Lead;
use crate::state::updates::UPDATE;

impl Gui {
    /// Says why the last action failed: over the page where that was and only there, unless the page says the same.
    pub(super) fn error(&mut self, ui: &mut Ui<'_>) {
        let told = take_told();
        if told.contains(&self.error_text) {
            self.error.close(ui);
        }
        if told.contains(&self.shared.controls.error) {
            close_message(ui, PLAYER);
            self.shared.controls.error.clear();
        }
        if let Some(error) = self
            .shared
            .error
            .take_if(|_| !ui.is_dialog_open(UPDATE))
            .filter(|error| !told.contains(&error.text))
        {
            let key = self.error.next(ui, self.page);
            let toast =
                message(ui, "That did not work").danger().description(&error.text).key(key).persistent();
            self.shared.offer(toast, &error, Lead::Error);
            self.error_text = error.text;
        }
        self.error.keep_to(ui, self.page);
        self.model.shared.problem.keep_to(ui, self.model.page);
    }
}
