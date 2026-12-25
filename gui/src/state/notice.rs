//! A message that stays until it is closed or the page where it came up is left.

use cpui::Ui;

use super::message::close_message;
use crate::nav::Page;

/// The key of a message, of which one shows at a time.
pub struct Notice {
    name: &'static str,
    shown: u64,
    on: Option<Page>,
}

impl Notice {
    pub fn new(name: &'static str) -> Notice {
        Notice { name, shown: 0, on: None }
    }

    /// Closes the message shown now. Returns the key for the next one, which belongs to `page`.
    pub fn next(&mut self, ui: &mut Ui<'_>, page: Page) -> (&'static str, u64) {
        self.close(ui);
        self.shown += 1;
        self.on = Some(page);
        (self.name, self.shown)
    }

    /// Closes the message if it belongs to another page than `page`.
    pub fn keep_to(&mut self, ui: &mut Ui<'_>, page: Page) {
        if self.on.is_some_and(|on| on != page) {
            self.close(ui);
        }
    }

    pub fn close(&mut self, ui: &mut Ui<'_>) {
        if self.on.take().is_some() {
            close_message(ui, (self.name, self.shown));
        }
    }

    #[cfg(test)]
    pub fn is_shown(&self) -> bool {
        self.on.is_some()
    }
}
