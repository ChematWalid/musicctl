//! Where the buttons lead that `components/remedy.rs` has for a problem.

use cpui::{Action as _, Ui};

use super::Gui;
use crate::args;
use crate::nav::{Command, Page};
use crate::state::config::Wrong;
use crate::state::filter::Filter;
use crate::state::model::Model;
use crate::state::news;
use crate::state::problem::{Action, Lead};
use crate::state::tabs::UpkeepTab;
use crate::state::upkeep::orphans_command;

impl Gui {
    pub(super) fn follow_remedies(&mut self, ui: &mut Ui<'_>) {
        self.follow_library(ui);
        self.follow_problem(ui);
        self.follow_upkeep(ui);
        if ui.action(Command::Programs) {
            self.model.setup.now.reload();
            self.page = Page::Programs;
        }
        if ui.action(Command::News) {
            self.shared.open_url(ui, news::page());
        }
        if ui.action(Command::Rules) {
            self.page = Page::Smart;
        }
        let Model { shared, counting, .. } = &mut self.model;
        if ui.action(Command::CountPlays) {
            counting.switch(ui, shared, true);
        }
        if ui.action(Command::ImportPlays) {
            shared.import_plays(ui);
        }
        if ui.action(Command::UpdatePlayers) {
            shared.update_sinks(ui, "Update players".into(), args!["players", "sync"]);
        }
        if ui.action(Command::RestoreSettings) {
            shared.act(ui, args!["config", "restore"], "The last settings that worked are back");
        }
    }

    /// What is shown in Maintenance, and looked for now.
    fn follow_upkeep(&mut self, ui: &mut Ui<'_>) {
        if ui.action(Command::Orphans) {
            self.shared.preview(ui, "Songs in no playlist", orphans_command());
            self.page = Page::Upkeep;
            self.shared.here.tabs.upkeep = UpkeepTab::Health;
        }
        if ui.action(Command::InNoPlaylist) {
            self.model.open_filtered(ui, Filter { in_no_playlist: true, ..Filter::default() });
        }
        if ui.action(Command::Duplicates) {
            self.page = Page::Upkeep;
            self.shared.here.tabs.upkeep = UpkeepTab::Duplicates;
            let Model { shared, upkeep, .. } = &mut self.model;
            if !upkeep.duplicates.loading {
                shared.find_duplicates(ui, &mut upkeep.duplicates);
            }
        }
    }

    /// Where the problem of a button lies: a setting, or the folder of a file.
    fn follow_problem(&mut self, ui: &mut Ui<'_>) {
        for &lead in Lead::all() {
            if !ui.action(lead) {
                continue;
            }
            let why = lead.problem();
            if why.action != Action::EditSettings {
                if !why.folder.is_empty() {
                    self.shared.open_folder(ui, why.folder);
                }
                continue;
            }
            self.model.show_setting(&why.setting);
            self.model.settings.drafts.wrong = Some(Wrong { why, is_seen: false });
        }
    }

    /// What helps when a folder of the library is not there, or a file of Tarab is damaged.
    fn follow_library(&mut self, ui: &mut Ui<'_>) {
        if ui.action(Command::Folders) {
            self.model.setup.folders.reload();
            self.model.show_setting("folders");
        }
        if ui.action(Command::SetAside) {
            self.shared.ask_to_set_aside(ui);
        }
        if ui.action(Command::LookAgain) {
            self.model.library_changed();
        }
        if ui.action(Command::KeepLibrary) {
            self.shared.keep_library(ui);
        }
    }
}
