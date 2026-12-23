//! Instead of an empty library: its folder is not there.

use cpui::{IconName, Ui};

use super::empty::empty_with;
use crate::theme::space;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MissingLibrary {
    TryAgain,
    /// Choose where it is.
    Choose,
}

/// `problem` says which folder is missing.
pub fn missing_library(ui: &mut Ui<'_>, problem: &str) -> Option<MissingLibrary> {
    let mut chosen = None;
    empty_with(ui, IconName::Warning, "Your library is not there", problem, |ui| {
        ui.flow().w_fill().gap(space::SMALL).justify_center().children(|ui| {
            if ui.button("Try again").icon(IconName::Refresh).primary().clicked() {
                chosen = Some(MissingLibrary::TryAgain);
            }
            if ui.button("Choose where it is…").icon(IconName::Folder).outline().clicked() {
                chosen = Some(MissingLibrary::Choose);
            }
        });
    });
    chosen
}
