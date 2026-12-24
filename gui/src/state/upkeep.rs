//! What is wrong with the files, and its repair.

use cpui::Ui;
use serde::Deserialize;
use serde_json::{Map, Value};

use super::job_report::report;
use super::loaded::Loaded;
use super::problem::Action;
use super::refused::Refused;
use super::shared::Shared;
use crate::args;

#[derive(Default)]
pub struct Upkeep {
    pub duplicates: Loaded<Duplicates>,
    pub health: Loaded<Health>,
    /// What was done about lyrics that are missing.
    pub lyrics: Loaded<Value>,
    pub plugins: Loaded<Value>,
}

/// Files with the same recording.
#[derive(Deserialize)]
pub struct Duplicates {
    pub groups: Vec<Group>,
    /// The files that took the place of others; empty after a look without a merge.
    pub merged: Map<String, Value>,
    pub trash: String,
    pub failed: Vec<Value>,
}

#[derive(Deserialize)]
pub struct Group {
    pub keep: String,
    pub others: Vec<String>,
}

/// Problems of the library.
#[derive(Deserialize)]
pub struct Health {
    pub findings: Vec<Finding>,
}

#[derive(Deserialize)]
pub struct Finding {
    pub severity: String,
    pub message: String,
    #[serde(default)]
    pub fixable: bool,
    /// What helps.
    #[serde(default)]
    pub action: Action,
    /// A song that a sync could not download.
    #[serde(default)]
    pub song: Option<Refused>,
}

/// A sync that also deletes songs that no playlist has.
pub fn orphans_command() -> Vec<String> {
    args!["sync", "--prune-orphans"]
}

/// Repairs what can be repaired.
pub fn fix_command() -> Vec<String> {
    args!["doctor", "--fix"]
}

/// Keeps one file of each group.
pub fn merge_command() -> Vec<String> {
    args!["duplicates", "--merge"]
}

impl Shared {
    pub fn find_duplicates(&mut self, ui: &Ui<'_>, slot: &mut Loaded<Duplicates>) {
        self.duplicates(ui, slot, args!["duplicates"]);
    }

    /// Asks, then keeps one file of each group.
    pub fn merge_duplicates(&mut self, ui: &mut Ui<'_>) {
        let text = "Keeps one file of each group, the one named first. The others go to a trash \
                    folder, and playlists use the file that stays.";
        self.ask(ui, "Merge duplicates?", text, "Merge", |model, ui| {
            model.shared.duplicates(ui, &mut model.upkeep.duplicates, merge_command());
        });
    }

    fn duplicates(&mut self, ui: &Ui<'_>, slot: &mut Loaded<Duplicates>, args: Vec<String>) {
        self.read_job(ui, "Look for duplicates", slot, |model| &mut model.upkeep.duplicates, args);
    }

    pub fn check_health(&mut self, ui: &Ui<'_>, slot: &mut Loaded<Health>) {
        self.read_job(ui, "Look for problems", slot, |model| &mut model.upkeep.health, args!["doctor"]);
    }

    /// Asks, then repairs what can be repaired.
    ///
    /// The findings are those from before the repair, so it looks again.
    pub fn fix_health(&mut self, ui: &mut Ui<'_>) {
        let text = "Repairs what can be repaired. Changes to playlists can be undone.";
        self.ask(ui, "Fix problems?", text, "Fix", |model, ui| {
            model.upkeep.health.begin();
            model.shared.start(ui, "Fix problems", fix_command(), |model, ui, result| {
                report(model, ui, "Fix problems", result);
                model.shared.check_health(ui, &mut model.upkeep.health);
            });
        });
    }

    /// Does `action` ("fix" or "check") about lyrics that are missing, as the job `title`.
    pub fn look_after_lyrics(&mut self, ui: &Ui<'_>, slot: &mut Loaded<Value>, title: &str, action: &str) {
        self.read_job(ui, title, slot, |model| &mut model.upkeep.lyrics, args!["lyrics", action]);
    }

    pub fn read_plugins(&self, ui: &Ui<'_>, slot: &mut Loaded<Value>) {
        self.read(ui, slot, |model| &mut model.upkeep.plugins, args!["plugins"]);
    }
}
