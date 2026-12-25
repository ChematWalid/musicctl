//! What this version has that the one before had not: said once after an update.

use cpui::Ui;

use super::message::message;
use super::model::Model;
use crate::nav::Command;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
/// The version that has the news, and the news in one line.
pub const NEWS: (&str, &str) = (
    "0.3.0",
    "57 themes and your own, settings in groups with a search, and Cancel for a change that waits.",
);

/// The page of the release of this version.
pub fn page() -> String {
    page_of(VERSION)
}

pub fn page_of(version: &str) -> String {
    format!("https://github.com/ChematWalid/musicctl/releases/tag/v{version}")
}

impl Model {
    /// For the first time that the window is drawn.
    pub fn tell_news(&mut self, ui: &mut Ui<'_>) {
        VERSION.clone_into(&mut self.window.state.version);
        if std::mem::take(&mut self.window.updated) {
            let toast = message(ui, format_args!("Updated to musicctl {VERSION}")).success();
            toast.description(NEWS.1).action("What is new", Command::News);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_release_has_news_of_its_own() {
        assert_eq!(NEWS.0, VERSION, "write one line about what is new");
    }
}
