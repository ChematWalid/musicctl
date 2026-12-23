//! What the menus about playlists ask for.

use std::ffi::OsStr;
use std::path::{Path, PathBuf};

use cpui::Ui;

use super::asked::{LibraryAction, PlaylistAction, SongAction, Wish};
use super::library::Source;
use super::model::Model;
use super::picked::Picked;
use super::playlists::{IMPORT, Import, MERGE, Merge, PLAYLIST_FILES, SLICE, Slice};
use super::shared::Shared;
use super::smart::Rule;
use crate::args;
use crate::nav::Page;

/// Title of the job that pushes.
pub const PUSH: &str = "Push to YouTube Music";

/// Who can see a playlist that is new on YouTube Music, as value and text. The first unless somebody chooses.
pub const PRIVACY: [(&str, &str); 3] =
    [("PRIVATE", "Private: only you"), ("UNLISTED", "Unlisted: who has the link"), ("PUBLIC", "Public")];

/// What is filled in in the dialogs about playlists.
#[derive(Default)]
pub struct Forms {
    /// The playlist that the open one is about.
    pub playlist: String,
    pub merge: Merge,
    pub slice: Slice,
    /// The files that are being imported.
    pub import: Import,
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
            LibraryAction::Import => shared.choose_imports(ui, Model::import),
            LibraryAction::ExportAll(format) => shared.export_all_playlists(ui, format),
        }
    }

    /// Asks how to import playlist `files`, of which there is at least one.
    fn import(&mut self, ui: &mut Ui<'_>, files: Vec<PathBuf>) {
        let name = files[0].file_stem().map(|stem| stem.to_string_lossy().into_owned());
        self.forms.import = Import { files, name: name.unwrap_or_default(), ..Import::default() };
        ui.open_dialog(IMPORT);
    }

    /// Files from the file manager: playlists are imported, others copied into the library, if musicctl knows
    /// them. Asks before both.
    pub fn add_files(&mut self, ui: &mut Ui<'_>, files: Vec<PathBuf>) {
        let (playlists, songs): (Vec<_>, Vec<_>) = files.into_iter().partition(|file| is_playlist(file));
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

    /// Something asked of the playlist `name`.
    pub fn on_playlist(&mut self, ui: &mut Ui<'_>, name: &str, action: PlaylistAction) {
        let (shared, forms) = (&mut self.shared, &mut self.forms);
        match action {
            // As it is: a pipeline has no song twice.
            PlaylistAction::Songs(SongAction::Play) => shared.play_playlist(ui, name, &[]),
            PlaylistAction::Songs(SongAction::Shuffle) => {
                shared.play_playlist(ui, name, &args!["--shuffle=on"]);
            }
            PlaylistAction::Songs(action) => {
                self.on_songs(ui, &Picked::all(Source::Playlist(name.to_owned())), action);
            }
            PlaylistAction::EditRule => shared.edit_rule_of(ui, name),
            PlaylistAction::Pin(pinned) => shared.pin_playlist(ui, name, pinned),
            PlaylistAction::Undo => shared.undo_in(ui, name.to_owned(), "Redo"),
            PlaylistAction::Versions => {
                forms.playlist = name.to_owned();
                self.show_versions(ui, name);
            }
            PlaylistAction::SaveOrder => self.browse.save_order(ui, shared),
            PlaylistAction::Rename => shared.rename_playlist(ui, name),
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
            PlaylistAction::Push => shared.ask_to_push(ui, &[name.to_owned()], PRIVACY[0].0),
            PlaylistAction::Export(format) => shared.export_playlist(ui, name, format),
            PlaylistAction::Delete => shared.delete_playlist(ui, name),
        }
    }
}

fn is_playlist(file: &Path) -> bool {
    let known = |extension: &OsStr| PLAYLIST_FILES.iter().any(|it| extension.eq_ignore_ascii_case(it));
    file.extension().is_some_and(known)
}

impl Shared {
    /// Plays the playlist `name` with more `options` of `play`.
    pub fn play_playlist(&mut self, ui: &Ui<'_>, name: &str, options: &[String]) {
        self.play(ui, [&args!["play", "--background"], options, &args!["--", name]].concat());
    }

    /// Asks, then replaces these playlists on YouTube Music, all of them if none is named.
    pub fn ask_to_push(&mut self, ui: &mut Ui<'_>, names: &[String], privacy: &str) {
        let what = if names.is_empty() { "all playlists".to_owned() } else { names.join(", ") };
        let seen = match privacy {
            "PUBLIC" => "Everybody can find those that are new there.",
            "UNLISTED" => "Who has the link can see those that are new there.",
            _ => "Only you can see those that are new there.",
        };
        let text = format!(
            "Songs that you added only on YouTube Music are lost there, unless you pull first. \
             This pushes {what}. {seen}"
        );
        let args = push_command(names, privacy);
        self.ask(ui, "Push to YouTube Music?", text, "Push", move |model, ui| {
            model.shared.run(ui, PUSH, args);
        });
    }
}

/// Pushes the playlists `names`, or all of them if there is none.
pub fn push_command(names: &[String], privacy: &str) -> Vec<String> {
    let mut args = args!["push", "ytmusic", format!("--privacy={privacy}")];
    args.push(if names.is_empty() { "--all" } else { "--" }.into());
    args.extend_from_slice(names);
    args
}
