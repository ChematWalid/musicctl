//! Where the library is, and what can be done about that.

use cpui::{IconName, Ui};

use crate::state::setup::{Folders, Place};
use crate::state::trash::Trash;
use crate::text::{bytes, count_tracks};
use crate::theme::space;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum FolderEvent {
    /// Open this one in the file manager.
    Open(String),
    /// Take the library to another folder.
    Move,
    /// Go on with a move to this folder.
    GoOn(String),
    /// Forget that move.
    Forget,
    /// Use the library in another folder.
    Use,
    /// Delete for good what is in the trash.
    EmptyTrash(Trash),
}

/// Why what changes the place of the library cannot be used now.
pub const WAITS: &str = "musicctl is working. Wait until that is done, or cancel it in Activity.";

/// `busy` while something is being done with the library.
pub fn folders(ui: &mut Ui<'_>, folders: &Folders, busy: bool) -> Option<FolderEvent> {
    let mut event = None;
    ui.column().w_fill().gap(space::MEDIUM).children(|ui| {
        let songs = count_tracks(folders.songs.items);
        let playlists = match folders.playlists.items {
            1 => "1 playlist".to_owned(),
            n => format!("{n} playlists"),
        };
        for (name, place, items) in
            [("Your songs", &folders.songs, songs), ("Your playlists", &folders.playlists, playlists)]
        {
            event = ui.key(name, |ui| one(ui, name, place, &items)).or(event.take());
        }
        if folders.trash.size > 0 && trash(ui, &folders.trash, busy) {
            event = Some(FolderEvent::EmptyTrash(folders.trash));
        }
        if let Some(going) = &folders.unfinished_move {
            event = unfinished(ui, going.in_use, &going.folder, busy).or(event.take());
        }
        ui.flow().w_fill().gap(space::SMALL).children(|ui| {
            let off = busy || folders.unfinished_move.is_some();
            let gone = !folders.songs.problem.is_empty();
            if ui.button("Move…").icon(IconName::Folder).outline().disabled(off || gone).clicked() {
                event = Some(FolderEvent::Move);
            }
            if ui.button("Use another folder…").outline().disabled(off).clicked() {
                event = Some(FolderEvent::Use);
            }
        });
        if busy {
            ui.text(WAITS).muted().text_sm().w_fill();
        }
        let about = "“Move” takes songs and playlists to another folder. “Use another folder” moves nothing: \
                     it opens a library that is there already, or begins an empty one.";
        ui.text(about).muted().text_sm().w_fill();
    });
    event
}

fn one(ui: &mut Ui<'_>, name: &str, place: &Place, items: &str) -> Option<FolderEvent> {
    let mut event = None;
    ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
        ui.column().w_fill().gap(space::HAIR).children(|ui| {
            ui.text(name).font_medium();
            ui.text(&place.path).w_fill().selectable();
            let about = if !place.problem.is_empty() {
                place.problem.clone()
            } else if place.exists {
                format!("{items}, {}. {} free.", bytes(place.size), bytes(place.free))
            } else {
                "Not there yet: it is made with the first song.".to_owned()
            };
            ui.text(about).muted().text_sm().w_fill();
        });
        let open = ui.button("Open folder").icon(IconName::ExternalLink).ghost().disabled(!place.exists);
        if open.aria_label(format_args!("Open the folder of {}", name.to_lowercase())).clicked() {
            event = Some(FolderEvent::Open(place.path.clone()));
        }
    });
    event
}

/// Whether it is to be emptied.
fn trash(ui: &mut Ui<'_>, trash: &Trash, busy: bool) -> bool {
    let mut empty = false;
    ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
        ui.column().w_fill().gap(space::HAIR).children(|ui| {
            ui.text("Trash").font_medium();
            let place = if trash.same_disk { "" } else { " It is on another disk than your songs." };
            let about = format!(
                "{}, {}. They went with a daily playlist, or were there twice.{place}",
                count_tracks(trash.songs),
                bytes(trash.size)
            );
            ui.text(about).muted().text_sm().w_fill();
        });
        empty = ui.button("Empty the trash…").icon(IconName::Trash).ghost().disabled(busy).clicked();
    });
    empty
}

fn unfinished(ui: &mut Ui<'_>, in_use: bool, folder: &str, busy: bool) -> Option<FolderEvent> {
    let mut event = None;
    let about = if in_use {
        "The library is in its new place. Some old files are still to be deleted."
    } else {
        "The library is still in its old place, and works."
    };
    ui.alert(about).warning().title(format_args!("The move to {folder} has not ended"));
    ui.flow().w_fill().gap(space::SMALL).children(|ui| {
        if ui.button("Go on with the move").primary().disabled(busy).clicked() {
            event = Some(FolderEvent::GoOn(folder.to_owned()));
        }
        if ui.button("Forget it").outline().disabled(busy).tooltip("Nothing is deleted").clicked() {
            event = Some(FolderEvent::Forget);
        }
    });
    event
}
