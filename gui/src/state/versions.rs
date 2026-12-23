//! How a playlist was before its last changes.

use cpui::Ui;
use serde::Deserialize;

use super::model::Model;
use super::shared::Shared;
use crate::args;
use crate::text::long_day;

/// Id of the dialog that shows them.
pub const VERSIONS: &str = "versions";

#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct Versions {
    pub playlist: String,
    /// Newest first.
    pub versions: Vec<Version>,
}

/// The playlist until one of its changes.
#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Version {
    pub id: String,
    /// When it was changed, in the time of this computer: `2026-12-31T23:59:59+01:00`.
    until: String,
    pub tracks: usize,
    /// What was done then, in words.
    pub change: String,
}

impl Version {
    /// "Thursday 31 December, 23:59".
    pub fn until(&self) -> String {
        match self.until.split_once('T') {
            Some((day, time)) => format!("{}, {}", long_day(day), time.get(..5).unwrap_or(time)),
            None => self.until.clone(),
        }
    }
}

impl Model {
    /// Shows the earlier versions of the playlist `name`.
    pub fn show_versions(&mut self, ui: &mut Ui<'_>, name: &str) {
        self.versions.clear();
        let args = args!["undo", "--list", "--", name];
        self.shared.read(ui, &mut self.versions, |model| &mut model.versions, args);
        ui.open_dialog(VERSIONS);
    }
}

impl Shared {
    /// Makes `playlist` what it was in `version`. The toast offers to undo that.
    pub fn go_back(&mut self, ui: &Ui<'_>, playlist: &str, version: &Version) {
        let args = args!["undo", format!("--to={}", version.id), "--", playlist];
        self.edit(ui, playlist, args, format!("{playlist} is as it was until {}", version.until()));
    }
}
