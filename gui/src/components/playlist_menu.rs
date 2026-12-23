//! The menus about playlists.

use cpui::{IconName, Ui};

use crate::state::library::Playlist;
use crate::state::playlists::{FORMATS, Target};

/// What the user asked of the playlists as a whole.
pub enum LibraryEvent {
    New,
    Import,
    /// In this format.
    ExportAll(&'static str),
}

/// The "+" next to the list of playlists.
pub fn library_menu(ui: &mut Ui<'_>) -> Option<LibraryEvent> {
    let add = ui.button("New or import").icon(IconName::Plus).icon_only().ghost().small();
    let add = add.tooltip("New playlist, import, export").response();
    let mut event = None;
    ui.dropdown_menu(&add).children(|ui| {
        if ui.menu_item("New playlist…").icon(IconName::Plus).clicked() {
            event = Some(LibraryEvent::New);
        }
        if ui.menu_item("Import files…").icon(IconName::Download).clicked() {
            event = Some(LibraryEvent::Import);
        }
        ui.submenu("Export all as").icon(IconName::Upload).children(|ui| {
            if let Some(format) = formats(ui) {
                event = Some(LibraryEvent::ExportAll(format));
            }
        });
    });
    event
}

/// What the user asked of one playlist.
pub enum PlaylistEvent {
    /// Change the rule that fills it.
    EditRule,
    /// Keep it at the top, or no longer.
    Pin(bool),
    Undo,
    /// Look at how it was before, and go back.
    Versions,
    /// Keep the order that is shown now.
    SaveOrder,
    Rename,
    /// Change the order of its songs at random.
    Shuffle,
    RemoveDuplicates,
    /// Add other playlists to it.
    Merge,
    /// Make a new playlist of a part.
    Slice,
    /// In this format.
    Export(&'static str),
    Delete,
}

/// What decides about the menu of a playlist.
#[derive(Clone, Copy)]
pub struct PlaylistMenu {
    /// A playlist is being changed.
    pub locked: bool,
    /// It is shown in another order than its own.
    pub sorted: bool,
    /// A rule fills it.
    pub smart: bool,
    /// It is at the top.
    pub pinned: bool,
}

impl PlaylistMenu {
    /// Where `playlist` is one of several.
    pub fn of(playlist: &Playlist, locked: bool) -> PlaylistMenu {
        PlaylistMenu { locked, sorted: false, smart: playlist.rule.is_some(), pinned: playlist.favourite }
    }

    /// The "More" button.
    pub fn button(self, ui: &mut Ui<'_>) -> Option<PlaylistEvent> {
        let more = ui.button("More").icon(IconName::More).outline().response();
        ui.dropdown_menu(&more).children(|ui| self.items(ui)).flatten()
    }

    /// What is in the menu.
    pub fn items(self, ui: &mut Ui<'_>) -> Option<PlaylistEvent> {
        let PlaylistMenu { locked, sorted, smart, pinned } = self;
        let mut event = None;
        if smart && ui.menu_item("Edit rule…").icon(IconName::Star).clicked() {
            event = Some(PlaylistEvent::EditRule);
        }
        let pin = if pinned { "Unpin" } else { "Pin to the top" };
        if ui.menu_item(pin).icon(IconName::Pin).disabled(locked).clicked() {
            event = Some(PlaylistEvent::Pin(!pinned));
        }
        if sorted && ui.menu_item("Save this order").icon(IconName::Check).disabled(locked).clicked() {
            event = Some(PlaylistEvent::SaveOrder);
        }
        for (text, icon, chosen) in [
            ("Undo last change", IconName::Undo, PlaylistEvent::Undo),
            ("Earlier versions…", IconName::History, PlaylistEvent::Versions),
            ("Rename…", IconName::Edit, PlaylistEvent::Rename),
            ("Shuffle the order", IconName::Shuffle, PlaylistEvent::Shuffle),
            ("Remove duplicates", IconName::Copy, PlaylistEvent::RemoveDuplicates),
            ("Add other playlists…", IconName::GitMerge, PlaylistEvent::Merge),
            ("New playlist from this…", IconName::Scissors, PlaylistEvent::Slice),
        ] {
            if ui.menu_item(text).icon(icon).disabled(locked).clicked() {
                event = Some(chosen);
            }
        }
        ui.submenu("Export as").icon(IconName::Upload).children(|ui| {
            if let Some(format) = formats(ui) {
                event = Some(PlaylistEvent::Export(format));
            }
        });
        ui.menu_separator();
        if ui.menu_item("Delete…").icon(IconName::Trash).danger().disabled(locked).clicked() {
            event = Some(PlaylistEvent::Delete);
        }
        event
    }
}

/// Menu items to choose where tracks go.
pub fn target_items(ui: &mut Ui<'_>, playlists: &[Playlist]) -> Option<Target> {
    let mut target = None;
    if ui.menu_item("New playlist…").icon(IconName::Plus).clicked() {
        target = Some(Target::New);
    }
    ui.menu_separator();
    for Playlist { name, .. } in playlists {
        if ui.key(name, |ui| ui.menu_item(name).clicked()) {
            target = Some(Target::Existing(name.clone()));
        }
    }
    target
}

fn formats(ui: &mut Ui<'_>) -> Option<&'static str> {
    let mut chosen = None;
    for (format, text) in FORMATS {
        if ui.menu_item(text).clicked() {
            chosen = Some(format);
        }
    }
    chosen
}
