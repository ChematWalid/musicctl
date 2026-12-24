//! Changes to whole playlists, and their files.

use std::path::PathBuf;

use cpui::{FileDialog, Ui};

use super::job_report::report;
use super::library::Source;
use super::model::Model;
use super::shared::Shared;
use crate::args;

/// Ids of the dialogs about playlists.
pub const MERGE: &str = "merge";
pub const SLICE: &str = "slice";
pub const IMPORT: &str = "import";
/// The name of the job that imports.
const IMPORTING: &str = "Import playlists";

/// The dialog that asks for the format of a file.
pub const EXPORT: &str = "export";
/// The format that most players read.
const USUAL_FORMAT: &str = "m3u8";

/// How playlists are saved as files.
pub struct Export {
    pub format: String,
    /// All playlists, each as a file.
    pub all: bool,
}

impl Default for Export {
    fn default() -> Self {
        Export { format: USUAL_FORMAT.to_owned(), all: false }
    }
}

/// A playlist to put tracks into.
#[derive(Clone, Debug, PartialEq)]
pub enum Target {
    New,
    Existing(String),
}

/// Which tracks of a playlist a new one gets, and in which order.
#[derive(Default)]
pub struct Slice {
    /// Of the new playlist.
    pub name: String,
    pub artist: String,
    pub title: String,
    /// Playlists whose tracks are left out.
    pub exclude: Vec<String>,
    pub sort: &'static str,
    pub reverse: bool,
    /// 0: no limit.
    pub first: u32,
    pub last: u32,
    pub random: u32,
}

#[derive(Default)]
pub struct Import {
    pub files: Vec<PathBuf>,
    /// Of the playlist that a single file goes to.
    pub name: String,
    pub replace: bool,
    pub local_only: bool,
}

/// Playlists to add to another one.
#[derive(Default)]
pub struct Merge {
    pub playlists: Vec<String>,
    pub keep_duplicates: bool,
}

/// Those of `names` that are `old` become `new`.
pub fn rename<'a>(names: impl IntoIterator<Item = &'a mut String>, old: &str, new: &str) {
    names.into_iter().filter(|name| name.trim() == old).for_each(|name| new.clone_into(name));
}

impl Shared {
    pub fn create_playlist(&mut self, ui: &mut Ui<'_>) {
        self.prompt(ui, "New playlist", "Name", "", "Create", |model, ui, name| {
            let args = args!["playlist", "create", "--", name.as_str()];
            model.shared.edit_then(
                ui,
                &name,
                args,
                |name| format!("Created {name}"),
                |model, ui, name| {
                    model.open(ui, Source::Playlist(name));
                },
            );
        });
    }

    /// It may be what the last song came from, which nobody reports without a player.
    pub fn rename_playlist(&mut self, ui: &mut Ui<'_>, name: &str) {
        let old = name.to_owned();
        self.prompt(ui, format!("Rename {name}"), "New name", name, "Rename", move |model, ui, new| {
            let args = args!["playlist", "rename", "--", old.as_str(), new.as_str()];
            let before = old.clone();
            model.shared.edit_then(
                ui,
                &new,
                args,
                move |new| format!("Renamed {before} to {new}"),
                move |model, ui, new| {
                    model.shared.renamed.push((old.clone(), new.clone()));
                    if model.browse.source == Source::Playlist(old) {
                        model.open(ui, Source::Playlist(new));
                    }
                    model.shared.control(ui, args!["status"]);
                },
            );
        });
    }

    pub fn delete_playlist(&mut self, ui: &mut Ui<'_>, name: &str) {
        let playlist = name.to_owned();
        self.ask(
            ui,
            format!("Delete {name}?"),
            "Only the playlist goes, not its audio files. You can undo this.",
            "Delete",
            move |model, ui| {
                let args = args!["playlist", "delete", "--", playlist.as_str()];
                model.shared.edit(ui, &playlist, args, format!("Deleted {playlist}"));
            },
        );
    }

    /// Keeps the playlist `name` at the top of the sidebar, or no longer.
    pub fn pin_playlist(&mut self, ui: &Ui<'_>, name: &str, pinned: bool) {
        let (action, done) =
            if pinned { ("pin", "is at the top now") } else { ("unpin", "is not pinned now") };
        self.act(ui, args!["playlist", action, "--", name], format!("{name} {done}"));
    }

    pub fn shuffle_playlist(&mut self, ui: &Ui<'_>, name: &str) {
        self.edit(ui, name, args!["shuffle", "--", name], format!("Shuffled {name}"));
    }

    pub fn remove_duplicates(&mut self, ui: &Ui<'_>, name: &str) {
        self.edit(ui, name, args!["dedupe", "--", name], format!("Removed duplicates from {name}"));
    }

    pub fn merge_playlists(&mut self, ui: &Ui<'_>, target: &str, merge: Merge) {
        let how = if merge.keep_duplicates { "--force" } else { "--no-dupes" };
        let mut args = args!["merge", format!("--playlist={target}"), how, "--"];
        args.extend(merge.playlists);
        self.edit(ui, target, args, format!("Added playlists to {target}"));
    }

    pub fn slice_playlist(&mut self, ui: &Ui<'_>, source: &str, slice: &Slice) {
        let name = slice.name.trim();
        let args = slice.args(name, source);
        self.edit_then(
            ui,
            name,
            args,
            |name| format!("Created {name}"),
            |model, ui, name| {
                model.open(ui, Source::Playlist(name));
            },
        );
    }

    pub fn import_playlists(&mut self, ui: &Ui<'_>, import: &Import) {
        let mut args = args!["import"];
        if import.files.len() == 1 {
            args.push(format!("--playlist={}", import.name.trim()));
        }
        args.extend(import.replace.then(|| "--replace".into()));
        args.extend(import.local_only.then(|| "--no-download".into()));
        args.push("--".into());
        args.extend(import.files.iter().map(|file| file.to_string_lossy().into_owned()));
        self.start(ui, IMPORTING, args, |model, ui, result| {
            if !result.as_ref().is_ok_and(|it| model.shared.tell_failed_imports(ui, it)) {
                report(model, ui, IMPORTING, result);
            }
        });
    }

    /// Lets the user choose playlist files, and gives them to `run`.
    pub fn choose_imports(
        &mut self,
        ui: &mut Ui<'_>,
        run: impl FnOnce(&mut Model, &mut Ui<'_>, Vec<PathBuf>) + Send + 'static,
    ) {
        let known = self.lists().map(|lists| &lists.playlist_files[..]).unwrap_or_default();
        let ends: Vec<_> = known.iter().flat_map(|it| &it.extensions).map(String::as_str).collect();
        let dialog = FileDialog::open_files().title("Import playlists");
        let dialog = if ends.is_empty() { dialog } else { dialog.filter("Playlists", &ends) };
        self.choose(ui, dialog, run);
    }

    pub fn export_playlist(&mut self, ui: &mut Ui<'_>, name: &str, format: String) {
        let file = format!("{}.{format}", name.replace('/', "-"));
        let dialog = FileDialog::save_file().title(format!("Export {name}")).file_name(file);
        let name = name.to_owned();
        self.choose(ui, dialog, move |model, ui, files| {
            let file = files[0].to_string_lossy();
            let args = args![
                "export",
                format!("--format={format}"),
                format!("--output={file}"),
                "--",
                name.as_str()
            ];
            model.shared.act(ui, args, format!("Exported {name} to {file}"));
        });
    }

    pub fn export_all_playlists(&mut self, ui: &mut Ui<'_>, format: String) {
        let dialog = FileDialog::open_folder().title("Export all playlists to");
        self.choose(ui, dialog, move |model, ui, folder| {
            let folder = folder[0].to_string_lossy();
            let args = args![
                "export",
                "--all",
                format!("--format={format}"),
                format!("--output={}/", folder.trim_end_matches('/'))
            ];
            model.shared.act(ui, args, format!("Exported all playlists to {folder}"));
        });
    }
}

impl Slice {
    fn args(&self, name: &str, source: &str) -> Vec<String> {
        let mut args = args!["slice", format!("--into={name}")];
        for (option, text) in
            [("artist", self.artist.trim()), ("match", self.title.trim()), ("sort", self.sort)]
        {
            if !text.is_empty() {
                args.push(format!("--{option}={text}"));
            }
        }
        if self.first > 0 || self.last > 0 {
            let last = if self.last > 0 { self.last.to_string() } else { String::new() };
            args.push(format!("--range={}:{last}", self.first.max(1)));
        }
        if self.random > 0 {
            args.push(format!("--random={}", self.random));
        }
        args.extend(self.reverse.then(|| "--reverse".into()));
        if !self.exclude.is_empty() {
            args.push("--exclude".into());
            args.extend(self.exclude.iter().cloned());
        }
        args.extend(args!["--", source]);
        args
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn slices_use_only_what_is_filled_in() {
        let mut form = Slice { first: 5, ..Slice::default() };
        assert_eq!(form.args("New", "-x").join(" "), "slice --into=New --range=5: -- -x");
        form = Slice { last: 9, random: 3, artist: " A ".into(), exclude: args!["Z"], ..Slice::default() };
        let expected = "slice --into=N --artist=A --range=1:9 --random=3 --exclude Z -- S";
        assert_eq!(form.args("N", "S").join(" "), expected);
    }
}
