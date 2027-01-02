//! What the menus about playlists ask for.

use std::path::{Path, PathBuf};

use cpui::Ui;

use super::asked::{LibraryAction, PlaylistAction, SongAction, Wish};
use super::library::Source;
use super::lyrics_form::LyricsForms;
use super::model::Model;
use super::picked::Picked;
use super::placing::Placing;
use super::playlists::{EXPORT, Export, IMPORT, Import, MERGE, Merge, SLICE, Slice};
use super::push::PRIVATE;
use super::shared::Shared;
use super::smart::Rule;
use super::tags::TagForm;
use super::themes::is_theme;
use crate::args;
use crate::nav::Page;

/// What is filled in in the dialogs about playlists.
#[derive(Default)]
pub struct Forms {
    /// The playlist that the open one is about.
    pub playlist: String,
    pub merge: Merge,
    pub slice: Slice,
    pub export: Export,
    /// The files that are being imported.
    pub import: Import,
    pub tags: TagForm,
    pub lyrics: LyricsForms,
    pub place: Placing,
}

impl Forms {
    /// Asks how to save `playlist`, or all of them.
    fn ask_to_export(&mut self, ui: &mut Ui<'_>, playlist: Option<&str>) {
        playlist.unwrap_or_default().clone_into(&mut self.playlist);
        (self.export.all, self.export.several) = (playlist.is_none(), Vec::new());
        ui.open_dialog(EXPORT);
    }

    pub(super) fn ask_to_export_several(&mut self, ui: &mut Ui<'_>, names: Vec<String>) {
        (self.export.all, self.export.several) = (false, names);
        ui.open_dialog(EXPORT);
    }
}

impl Model {
    /// Something asked of the playlists as a whole.
    pub fn on_library(&mut self, ui: &mut Ui<'_>, action: LibraryAction) {
        let shared = &mut self.shared;
        match action {
            LibraryAction::New => shared.create_playlist(ui),
            LibraryAction::NewSmart => {
                self.smart.write(Rule::default(), true);
                self.page = Page::Smart;
            }
            LibraryAction::Sort(order) => {
                self.overview.look.order = order;
                self.page = Page::Playlists;
            }
            LibraryAction::Import => shared.choose_imports(ui, Model::import),
            LibraryAction::ExportAll => self.forms.ask_to_export(ui, None),
        }
    }

    /// Asks how to import playlist `files`, of which there is at least one.
    fn import(&mut self, ui: &mut Ui<'_>, files: Vec<PathBuf>) {
        let name = files[0].file_stem().map(|stem| stem.to_string_lossy().into_owned());
        self.forms.import = Import { files, name: name.unwrap_or_default(), ..Import::default() };
        ui.open_dialog(IMPORT);
    }

    /// Files from the file manager: themes and playlists are imported, others copied into the library, if Tarab
    /// knows them. Asks before the last two.
    pub fn add_files(&mut self, ui: &mut Ui<'_>, files: Vec<PathBuf>) {
        let (themes, files): (Vec<_>, Vec<_>) = files.into_iter().partition(|file| is_theme(file));
        self.import_themes(ui, themes);
        let (playlists, songs): (Vec<_>, Vec<_>) =
            files.into_iter().partition(|file| self.shared.is_playlist(file));
        if !playlists.is_empty() {
            self.import(ui, playlists);
        }
        if songs.is_empty() {
            return;
        }
        let what = if songs.len() == 1 { "1 file".to_owned() } else { format!("{} files", songs.len()) };
        let title = format!("Copy {what} into your library?");
        let about = "The originals stay where they are. Files that are no music are left out.";
        self.shared.ask(ui, title, about, "Copy", move |model, ui| {
            let files = songs.iter().map(|file| file.to_string_lossy().into_owned());
            let args = args!["import", "--"].into_iter().chain(files).collect();
            model.shared.run(ui, format!("Copy {what} into the library"), args);
        });
    }

    /// Something asked of the playlist `name`. It is played as a playlist: a pipeline has no song twice.
    pub fn on_playlist(&mut self, ui: &mut Ui<'_>, name: &str, action: PlaylistAction) {
        let (shared, forms) = (&mut self.shared, &mut self.forms);
        match action {
            PlaylistAction::Songs(SongAction::Play) => shared.play_playlist(ui, name, &[]),
            PlaylistAction::Songs(SongAction::Shuffle) => {
                shared.play_playlist(ui, name, &args!["--shuffle=on"]);
            }
            PlaylistAction::Songs(action) => {
                self.on_songs(ui, &Picked::all(Source::Playlist(name.to_owned())), action);
            }
            PlaylistAction::Refill | PlaylistAction::EditRule | PlaylistAction::DeleteRule => {
                self.on_rule_of(ui, name, &action);
            }
            PlaylistAction::Pin(pinned) => shared.pin_playlists(ui, &[name.to_owned()], pinned),
            PlaylistAction::Undo => shared.undo_in(ui, vec![name.to_owned()], "Redo"),
            PlaylistAction::Versions => {
                forms.playlist = name.to_owned();
                self.show_versions(ui, name);
            }
            PlaylistAction::SaveOrder => self.browse.save_order(ui, shared),
            PlaylistAction::Keep => self.daily.ask_to_save(ui, shared, name),
            PlaylistAction::Rename => shared.rename_playlist(ui, name),
            PlaylistAction::Cover(action) => shared.change_cover(ui, name, action),
            PlaylistAction::ShuffleOrder => shared.shuffle_playlist(ui, name),
            PlaylistAction::RemoveDuplicates => shared.remove_duplicates(ui, name),
            PlaylistAction::Merge => {
                (forms.playlist, forms.merge) = (name.to_owned(), Merge::default());
                ui.open_dialog(MERGE);
            }
            PlaylistAction::Slice => {
                forms.playlist = name.to_owned();
                forms.slice = Slice { name: format!("{name} (part)"), ..Slice::default() };
                ui.open_dialog(SLICE);
            }
            PlaylistAction::Recommend => self.wish = Some(Wish::For(name.to_owned())),
            PlaylistAction::Push => shared.ask_to_push(ui, &[name.to_owned()], PRIVATE),
            PlaylistAction::Export => forms.ask_to_export(ui, Some(name)),
            PlaylistAction::Delete => shared.delete_playlists(ui, vec![name.to_owned()]),
        }
    }

    /// Something asked of the rule that fills the playlist `name`.
    fn on_rule_of(&mut self, ui: &mut Ui<'_>, name: &str, action: &PlaylistAction) {
        let Some(rule) = self.shared.rule_of(name) else { return };
        match action {
            PlaylistAction::Refill => self.shared.rebuild_smart(ui, rule),
            PlaylistAction::DeleteRule => self.smart.ask_to_delete(ui, rule, true),
            _ => self.shared.edit_rule(ui, rule),
        }
    }
}

impl Shared {
    /// Whether `file` is one that `import` reads as a playlist.
    fn is_playlist(&self, file: &Path) -> bool {
        let mut known = self.lists().into_iter().flat_map(|lists| &lists.playlist_files);
        let end = file.extension().unwrap_or_default();
        known.any(|format| format.extensions.iter().any(|it| end.eq_ignore_ascii_case(it)))
    }

    /// Plays the playlist `name` with more `options` of `play`.
    pub fn play_playlist(&mut self, ui: &Ui<'_>, name: &str, options: &[String]) {
        self.play(ui, [&args!["play", "--background"], options, &args!["--", name]].concat());
    }
}
