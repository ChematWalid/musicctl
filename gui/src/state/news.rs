//! What this version has that the one before had not: said once after an update.

use cpui::Ui;

use super::message::message;
use crate::nav::Command;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
/// The version that has the news, and the news in one line.
pub const NEWS: (&str, &str) = (
    "0.4.2",
    "A push to YouTube Music says only what is wrong, problems are in plain sentences, and TAB completes everything.",
);

/// The page of the release of this version.
pub fn page() -> String {
    format!("https://github.com/ChematWalid/musicctl/releases/tag/v{VERSION}")
}

/// For an update of which musicctl has no notes.
pub(super) fn tell_in_short(ui: &mut Ui<'_>) {
    let toast = message(ui, format_args!("Updated to musicctl {VERSION}")).success();
    toast.description(NEWS.1).action("What is new", Command::News);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_release_has_news_of_its_own() {
        assert_eq!(NEWS.0, VERSION, "write one line about what is new");
    }
}
