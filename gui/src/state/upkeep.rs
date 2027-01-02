//! What is wrong with the files, and its repair.

use cpui::Ui;
use serde::Deserialize;
use serde_json::{Map, Value};

use super::activity::{Entry, Kind};
use super::job_report::report;
use super::loaded::{Loaded, answer};
use super::problem::{Action, Problem};
use super::refused::Refused;
use super::remedy::HasRemedy;
use super::shared::Shared;
use crate::args;
use crate::text::count;

#[derive(Default)]
pub struct Upkeep {
    pub duplicates: Loaded<Duplicates>,
    pub health: Loaded<Health>,
    /// Something changed since the last check.
    pub is_old: bool,
    /// A repair has ended, and its button is gone: the keyboard goes on to the check.
    pub was_repaired: bool,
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
    /// Files with the same name that are different recordings.
    #[serde(default)]
    pub different_audio: Vec<Vec<String>>,
    /// Whether the sound was compared, and not only names and lengths.
    #[serde(default)]
    pub by_sound: bool,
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
    /// Who found it.
    #[serde(default)]
    pub check: String,
    pub severity: String,
    pub message: String,
    /// What it is about: for files that may be the same song, their names.
    #[serde(default)]
    pub subject: String,
    #[serde(default)]
    pub fixable: bool,
    /// What helps.
    #[serde(default)]
    pub action: Action,
    /// The next step, or what the repair does.
    #[serde(default)]
    pub advice: String,
    #[serde(default)]
    pub setting: String,
    /// A song that a sync could not download.
    #[serde(default)]
    pub song: Option<Refused>,
}

impl HasRemedy for Finding {
    fn problem(&self) -> Problem {
        let Finding { message, action, setting, .. } = self;
        Problem { text: message.clone(), action: *action, setting: setting.clone(), ..Problem::default() }
    }
}

impl Finding {
    /// Whether it is about files that may be the same song.
    pub fn is_about_duplicates(&self) -> bool {
        self.action == Action::FindDuplicates && !self.subject.is_empty()
    }

    fn rank(&self) -> usize {
        ["error", "warning"].iter().position(|it| *it == self.severity).unwrap_or(2)
    }

    fn is_like(&self, other: &Finding) -> bool {
        (&self.check, self.action, &self.setting) == (&other.check, other.action, &other.setting)
    }
}

impl Health {
    /// The findings of one check that lead to the same, together: those that can be repaired here, or the others
    /// without missing songs. The worst come first.
    pub fn groups(&self, fixable: bool) -> Vec<Vec<&Finding>> {
        let mut found: Vec<&Finding> =
            self.findings.iter().filter(|it| it.fixable == fixable && it.song.is_none()).collect();
        found.sort_by_key(|finding| finding.rank());
        let mut groups: Vec<Vec<&Finding>> = Vec::new();
        for finding in found {
            match groups.iter_mut().find(|group| group[0].is_like(finding)) {
                Some(group) => group.push(finding),
                None => groups.push(vec![finding]),
            }
        }
        groups
    }

    /// How many can be repaired here.
    pub fn fixable(&self) -> usize {
        self.findings.iter().filter(|finding| finding.fixable).count()
    }

    /// What the repairs do, each once.
    fn repairs(&self) -> String {
        let mut all: Vec<&str> = Vec::new();
        for group in self.groups(true) {
            for advice in group.iter().map(|finding| finding.advice.as_str()) {
                if !advice.is_empty() && !all.contains(&advice) {
                    all.push(advice);
                }
            }
        }
        all.join("\n")
    }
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

impl Upkeep {
    /// `entry` ended. Unless it only looked, or played music, what was found may hold no longer.
    pub fn outdated(&mut self, entry: &Entry) {
        let only_looked = [("doctor", "--fix"), ("duplicates", "--merge")]
            .iter()
            .any(|(command, changes)| entry.has(command) && !entry.has(changes));
        self.is_old |= entry.kind != Kind::Playback && !only_looked;
    }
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
        let request = slot.begin();
        self.start(ui, "Look for problems", args!["doctor"], move |model, _, result| {
            model.upkeep.health.finish(request, answer(result));
            model.upkeep.is_old = false;
        });
    }

    /// Asks, then repairs what can be repaired.
    ///
    /// The findings are those from before the repair, so it looks again.
    pub fn fix_health(&mut self, ui: &mut Ui<'_>, health: &Health) {
        let fix = format!("Fix {}", count(health.fixable(), "problem"));
        self.ask(ui, format!("{fix}?"), health.repairs(), &fix, |model, ui| {
            model.upkeep.health.begin();
            model.shared.start(ui, "Fix problems", fix_command(), |model, ui, result| {
                report(model, ui, "Fix problems", result);
                model.shared.check_health(ui, &mut model.upkeep.health);
                model.upkeep.was_repaired = true;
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
