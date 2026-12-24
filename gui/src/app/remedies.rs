//! Where the buttons lead that `components/remedy.rs` has for a problem.

use cpui::Ui;

use super::Gui;
use crate::args;
use crate::nav::{Command, Page};
use crate::screens::setup::{PROGRAMS, SONGS, TASTE};
use crate::state::config::Wrong;
use crate::state::model::Model;
use crate::state::news;
use crate::state::problem::Problem;
use crate::state::upkeep::orphans_command;

impl Gui {
    pub(super) fn follow_remedies(&mut self, ui: &mut Ui<'_>) {
        self.follow_library(ui);
        self.follow_problem(ui);
        for (command, step) in
            [(Command::Songs, SONGS), (Command::Programs, PROGRAMS), (Command::Taste, TASTE)]
        {
            if ui.action(command) {
                self.model.setup.step = step;
                self.model.setup.now.reload();
                self.page = Page::Setup;
            }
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
        if ui.action(Command::Orphans) {
            shared.preview(ui, "Songs in no playlist", orphans_command());
            self.page = Page::Upkeep;
            self.upkeep.show_problems();
        }
    }

    /// Where the last problem lies: a setting, or the folder of a file.
    fn follow_problem(&mut self, ui: &mut Ui<'_>) {
        if ui.action(Command::Setting) {
            self.page = Page::Settings;
            let why = Problem::remembered();
            let options = self.model.shared.options.value.as_ref();
            self.settings.show_setting(options.and_then(|options| options.get(&why.setting)));
            self.model.settings.drafts.wrong = Some(Wrong { why, is_seen: false });
        }
        if ui.action(Command::OpenFolder) {
            self.shared.open_folder(ui, Problem::remembered().folder);
        }
    }

    /// What helps when a folder of the library is not there, or a file of musicctl is damaged.
    fn follow_library(&mut self, ui: &mut Ui<'_>) {
        if ui.action(Command::Folders) {
            self.page = Page::Settings;
            self.model.setup.folders.reload();
            self.settings.show_library();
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
