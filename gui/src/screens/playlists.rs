//! What the menus about playlists do, and the dialogs they open.

use cpui::Ui;

use crate::components::playlist_forms::{IMPORT, MERGE, SLICE, import_form, merge_form, slice_form};
use crate::components::playlist_menu::{LibraryEvent, PlaylistEvent};
use crate::components::versions_dialog::versions_dialog;
use crate::state::loaded::Loaded;
use crate::state::playlists::{Import, Merge, Slice};
use crate::state::shared::Shared;
use crate::state::versions::Versions;

#[derive(Default)]
pub struct Playlists {
    /// The playlist that the open dialog is about.
    playlist: String,
    merge: Merge,
    slice: Slice,
}

impl Playlists {
    /// Something asked of the playlists as a whole.
    pub fn on_library(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, event: LibraryEvent) {
        match event {
            LibraryEvent::New => shared.create_playlist(ui),
            LibraryEvent::Import => shared.choose_imports(ui, |model, ui, files| {
                let name = files[0].file_stem().map(|stem| stem.to_string_lossy().into_owned());
                let name = name.unwrap_or_default();
                model.import = Import { files, name, ..Import::default() };
                ui.open_dialog(IMPORT);
            }),
            LibraryEvent::ExportAll(format) => shared.export_all_playlists(ui, format),
        }
    }

    /// Something asked of the playlist `name`.
    pub fn on_playlist(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, name: &str, event: PlaylistEvent) {
        match event {
            PlaylistEvent::EditRule => shared.edit_rule_of(ui, name),
            PlaylistEvent::Pin(pinned) => shared.pin_playlist(ui, name, pinned),
            PlaylistEvent::Undo => shared.undo_in(ui, name.to_owned(), "Redo"),
            PlaylistEvent::Versions => {
                let name = name.to_owned();
                self.playlist.clone_from(&name);
                shared.later(ui, move |model, ui| model.show_versions(ui, &name));
            }
            PlaylistEvent::SaveOrder => {
                shared.later(ui, |model, ui| model.browse.save_order(ui, &mut model.shared))
            }
            PlaylistEvent::Rename => shared.rename_playlist(ui, name),
            PlaylistEvent::Shuffle => shared.shuffle_playlist(ui, name),
            PlaylistEvent::RemoveDuplicates => shared.remove_duplicates(ui, name),
            PlaylistEvent::Merge => {
                (self.playlist, self.merge) = (name.into(), Merge::default());
                ui.open_dialog(MERGE);
            }
            PlaylistEvent::Slice => {
                self.playlist = name.into();
                self.slice = Slice { name: format!("{name} (part)"), ..Slice::default() };
                ui.open_dialog(SLICE);
            }
            PlaylistEvent::Export(format) => shared.export_playlist(ui, name, format),
            PlaylistEvent::Delete => shared.delete_playlist(ui, name),
        }
    }

    pub fn dialogs(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        import: &mut Import,
        versions: &Loaded<Versions>,
    ) {
        if let Some(version) = versions_dialog(ui, &self.playlist, versions) {
            shared.go_back(ui, &self.playlist, &version);
        }
        let (playlist, names) = (&self.playlist, shared.playlist_names());
        let mut others = shared.playlist_options();
        others.retain(|(name, _)| name != playlist);
        if merge_form(ui, playlist, &others, &mut self.merge) {
            shared.merge_playlists(ui, playlist, std::mem::take(&mut self.merge));
        }
        if slice_form(ui, playlist, &others, names.contains(&self.slice.name), &mut self.slice) {
            shared.slice_playlist(ui, playlist, &self.slice);
        }
        let exists = names.iter().any(|name| name == import.name.trim());
        if import_form(ui, exists, import) {
            shared.import_playlists(ui, import);
        }
    }
}
