//! The folders of the library: where they are, moving them, and adding songs.

use cpui::{FileDialog, IconName, Ui};

use crate::args;
use crate::components::loaded::loaded;
use crate::components::setup::folders::{FolderEvent, folders};
use crate::nav::{Command, Page};
use crate::screens::setup::show_adding;
use crate::state::model::Model;
use crate::state::setup::Found;
use crate::state::shared::Shared;
use crate::theme::space;

/// Where the library is.
pub fn place(ui: &mut Ui<'_>, model: &mut Model) {
    let Model { shared, setup, .. } = model;
    setup.read_folders(ui, shared);
    let busy = shared.jobs.running() > 0;
    let mut event = None;
    loaded(ui, &setup.folders, |ui, found| event = folders(ui, found, busy));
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
}

pub fn adding(ui: &mut Ui<'_>, model: &mut Model) {
    show_adding(ui, &mut model.shared, &mut model.setup, &Found::default());
}

/// The way back to the guide for a new library, and to the part of it that is of use later.
pub fn guide(ui: &mut Ui<'_>, model: &mut Model) {
    let about = "The questions of the first start: folder, songs, programs, what you like, and what may be sent. \
         The programs also have a page of their own.";
    ui.text(about).muted().w_fill();
    ui.flow().w_fill().gap(space::SMALL).children(|ui| {
        if ui.button("Run the setup again").icon(IconName::Sparkle).outline().clicked() {
            model.shared.later(ui, |model, _| {
                model.setup.step = 0;
                model.setup.now.reload();
                model.page = Page::Setup;
            });
        }
        if ui.button("Show the programs").icon(IconName::Wrench).outline().clicked() {
            ui.trigger(Command::Programs);
        }
    });
}

/// Lets the user choose the folder of a library, and uses it.
pub fn choose_library(ui: &mut Ui<'_>, shared: &mut Shared) {
    let dialog = FileDialog::open_folder().title("Where is the library?");
    shared.choose(ui, dialog, |model, ui, folder| model.use_library(ui, &folder[0].to_string_lossy()));
}
