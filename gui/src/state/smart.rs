//! Playlists that musicctl fills by rules, and their rebuilding.

use std::collections::HashMap;

use cpui::Ui;
use serde::Deserialize;

use super::jobs::report;
use super::library::Source;
use super::shared::Shared;
use crate::args;

/// The tracks that rules find now, by the rule's name.
pub type Preview = HashMap<String, Vec<String>>;

#[derive(Deserialize)]
pub struct Rule {
    pub name: String,
    sort: Option<String>,
    limit: Option<u64>,
}

impl Rule {
    /// In a few words.
    pub fn describe(&self) -> String {
        let sort = self.sort.as_deref().filter(|sort| !matches!(*sort, "" | "none"));
        let sort = sort.map(|sort| format!("sorted by {}", sort.replace('_', " ")));
        let limit = self.limit.filter(|&limit| limit > 0).map(|limit| format!("at most {limit}"));
        let text = [sort, limit].into_iter().flatten().collect::<Vec<_>>().join(", ");
        if text.is_empty() { "all that match".into() } else { text }
    }
}

impl Shared {
    /// Shows the playlist that the rule `name` fills.
    pub fn open_smart(&mut self, ui: &mut Ui<'_>, name: String) {
        if self.known_playlists().iter().any(|p| p.name == name) {
            self.later(ui, |gui, ui| gui.open(ui, Source::Playlist(name)));
        } else {
            self.error = Some(format!("{name} is not built yet: rebuild it first."));
        }
    }

    pub fn rebuild_smart(&mut self, ui: &Ui<'_>, name: String) {
        let args = args!["smart", "refresh", "--", name.as_str()];
        let title = format!("Rebuild {name}");
        self.start(ui, title.clone(), args, move |gui, ui, result| {
            if result.as_ref().is_ok_and(|e| e.ok) {
                gui.shared.changed(ui, &name, &title);
            } else {
                report(gui, ui, &title, result);
            }
        });
    }

    pub fn rebuild_all_smart(&mut self, ui: &mut Ui<'_>) {
        let text = "Their tracks are replaced by what the rules find now. \
                    Each playlist's “More” menu can undo it.";
        self.ask(ui, "Rebuild all smart playlists?", text, "Rebuild", |gui, ui| {
            gui.shared.run(ui, "Rebuild smart playlists", args!["smart", "refresh"]);
        });
    }
}
