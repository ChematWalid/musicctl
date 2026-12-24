//! The folders of the library: where they are, moving them, and adding songs.

use cpui::{FileDialog, IconName, Ui};

use crate::args;
use crate::components::loaded::loaded;
use crate::components::section::section;
use crate::components::setup::folders::{FolderEvent, folders};
use crate::nav::Page;
use crate::screens::setup::show_adding;
use crate::state::setup::{Found, Setup};
use crate::state::shared::Shared;

pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, setup: &mut Setup) {
    setup.read_folders(ui, shared);
    let busy = shared.jobs.running() > 0;
    let mut event = None;
    section(ui, "Your library", "", |ui| {
        loaded(ui, &setup.folders, |ui, found| event = folders(ui, found, busy));
    });
    match event {
        Some(FolderEvent::Open(folder)) => shared.open_folder(ui, folder),
        Some(FolderEvent::Move) => {
            let dialog = FileDialog::open_folder().title("Move the library to");
            shared.choose(ui, dialog, |model, ui, folder| {
                model.shared.ask_to_move(ui, folder[0].to_string_lossy().into_owned());
            });
        }
        Some(FolderEvent::Use) => choose_library(ui, shared),
        Some(FolderEvent::EmptyTrash(trash)) => shared.ask_to_empty_trash(ui, trash),
        Some(FolderEvent::GoOn(folder)) => shared.move_library(ui, &args!["--", folder]),
        Some(FolderEvent::Forget) => shared.move_library(ui, &args!["--give-up"]),
        None => {}
    }
    section(ui, "Add songs from a folder", "", |ui| show_adding(ui, shared, setup, &Found::default()));
    if ui.button("Run the setup again").icon(IconName::Sparkle).outline().clicked() {
        shared.later(ui, |model, _| {
            model.setup.step = 0;
            model.setup.now.reload();
            model.page = Page::Setup;
        });
    }
}

/// Lets the user choose the folder of a library, and uses it.
pub fn choose_library(ui: &mut Ui<'_>, shared: &mut Shared) {
    let dialog = FileDialog::open_folder().title("Where is the library?");
    shared.choose(ui, dialog, |model, ui, folder| model.use_library(ui, &folder[0].to_string_lossy()));
}
