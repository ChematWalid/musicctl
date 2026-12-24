//! Where the buttons lead that `components/remedy.rs` has for a problem.

use cpui::Ui;

use super::Gui;
use crate::args;
use crate::nav::{Command, Page};
use crate::screens::setup::{PROGRAMS, SONGS, TASTE};
use crate::state::model::Model;
use crate::state::news;
use crate::state::upkeep::orphans_command;

impl Gui {
    pub(super) fn follow_remedies(&mut self, ui: &mut Ui<'_>) {
        if ui.action(Command::Folders) {
            self.page = Page::Settings;
            self.settings.show_library();
        }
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
        if ui.action(Command::KeepLibrary) {
            shared.act(ui, args!["library", "keep"], "The library goes on with this folder");
        }
        if ui.action(Command::Orphans) {
            shared.preview(ui, "Songs in no playlist", orphans_command());
            self.page = Page::Upkeep;
            self.upkeep.show_problems();
        }
    }
}
