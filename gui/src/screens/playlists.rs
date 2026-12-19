//! Changes to whole playlists: their menus, and the dialogs for those that need more than a name.

use std::path::PathBuf;

use cpui::{FileDialog, IconName, Ui};

use super::browse::Browse;
use crate::args;
use crate::state::library::Source;
use crate::state::shared::Shared;

const MERGE: &str = "merge";
const SLICE: &str = "slice";
const IMPORT: &str = "import";

/// Formats of `export` and `import`, with what they are for.
const FORMATS: [(&str, &str); 5] = [
    ("m3u8", "M3U8 (most players)"),
    ("xspf", "XSPF"),
    ("pls", "PLS"),
    ("csv", "CSV (spreadsheets)"),
    ("jspf", "JSPF"),
];

#[derive(Default)]
pub struct Forms {
    /// The playlist that the open dialog is about.
    playlist: String,
    merge: Vec<String>,
    keep_duplicates: bool,
    slice: Slice,
    import: Import,
}

#[derive(Default)]
struct Slice {
    name: String,
    artist: String,
    title: String,
    exclude: Vec<String>,
    sort: &'static str,
    reverse: bool,
    /// 0: no limit.
    first: u32,
    last: u32,
    random: u32,
}

#[derive(Default)]
struct Import {
    files: Vec<PathBuf>,
    name: String,
    replace: bool,
    local_only: bool,
}

impl Forms {
    /// The "More" button of a playlist.
    pub fn playlist_menu(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, name: &str) {
        let more = ui.button("More").icon(IconName::More).outline().response();
        let locked = shared.editing;
        ui.dropdown_menu(&more).children(|ui| {
            if ui.menu_item("Play shuffled").icon(IconName::Shuffle).clicked() {
                shared.play(ui, args!["play", "--shuffle", "--background", "--", name]);
            }
            ui.menu_separator();
            if ui.menu_item("Undo last change").icon(IconName::Undo).disabled(locked).clicked() {
                shared.undo_in(ui, name.to_owned(), "Redo");
            }
            if ui.menu_item("Rename…").icon(IconName::Edit).disabled(locked).clicked() {
                rename(ui, shared, name);
            }
            if ui.menu_item("Shuffle the order").icon(IconName::Shuffle).disabled(locked).clicked() {
                shared.edit(ui, name, args!["shuffle", "--", name], format!("Shuffled {name}"));
            }
            if ui.menu_item("Remove duplicates").icon(IconName::Copy).disabled(locked).clicked() {
                let done = format!("Removed duplicates from {name}");
                shared.edit(ui, name, args!["dedupe", "--", name], done);
            }
            if ui.menu_item("Add other playlists…").icon(IconName::GitMerge).disabled(locked).clicked() {
                (self.playlist, self.merge, self.keep_duplicates) = (name.into(), Vec::new(), false);
                ui.open_dialog(MERGE);
            }
            if ui.menu_item("New playlist from this…").icon(IconName::Scissors).disabled(locked).clicked() {
                self.playlist = name.into();
                self.slice = Slice { name: format!("{name} (part)"), ..Slice::default() };
                ui.open_dialog(SLICE);
            }
            ui.submenu("Export as").icon(IconName::Upload).children(|ui| {
                if let Some(format) = formats_menu(ui) {
                    export(ui, shared, name, format);
                }
            });
            ui.menu_separator();
            if ui.menu_item("Delete…").icon(IconName::Trash).danger().disabled(locked).clicked() {
                let playlist = name.to_owned();
                shared.ask(
                    ui,
                    format!("Delete {name}?"),
                    "Only the playlist goes, not its audio files. You can undo this.",
                    "Delete",
                    move |gui, ui| {
                        let args = args!["playlist", "delete", "--", playlist.as_str()];
                        gui.shared.edit(ui, &playlist, args, format!("Deleted {playlist}"));
                    },
                );
            }
        });
    }

    fn merge(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let target = self.playlist.clone();
        ui.dialog(MERGE).title(format_args!("Add playlists to {target}")).children(|ui| {
            let about = "Their tracks go to the end. The other playlists stay as they are.";
            ui.text(about).muted().w_fill();
            let names = others(shared, &target);
            ui.field("Playlists").children(|ui| {
                ui.multi_combobox(&mut self.merge, &names).placeholder("Choose playlists").w_fill();
            });
            ui.checkbox(&mut self.keep_duplicates, "Also add tracks that are there already");
            if actions(ui, MERGE, "Add", !self.merge.is_empty()) {
                let how = if self.keep_duplicates { "--force" } else { "--no-dupes" };
                let mut args = args!["merge", format!("--playlist={target}"), how, "--"];
                args.append(&mut self.merge);
                shared.edit(ui, &target, args, format!("Added playlists to {target}"));
            }
        });
    }

    fn slice(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let (source, form) = (self.playlist.clone(), &mut self.slice);
        ui.dialog(SLICE).title(format_args!("New playlist from {source}")).children(|ui| {
            ui.text("Takes the tracks that match everything you fill in.").muted().w_fill();
            let mut enter = false;
            let exists = shared.playlist_names().contains(&form.name);
            let name = ui.field("Name").required();
            name.when(exists, |f| f.error("This playlist exists: its tracks will be replaced."))
                .children(|ui| enter |= ui.text_input(&mut form.name).w_fill().submitted());
            ui.row().w_fill().gap(12).children(|ui| {
                ui.field("Artist contains")
                    .children(|ui| enter |= ui.text_input(&mut form.artist).w_fill().submitted());
                ui.field("Title contains")
                    .children(|ui| enter |= ui.text_input(&mut form.title).w_fill().submitted());
            });
            ui.field("Leave out tracks that are also in").children(|ui| {
                let names = others(shared, &source);
                ui.multi_combobox(&mut form.exclude, &names).placeholder("No playlist").w_fill();
            });
            ui.row().w_fill().gap(12).children(|ui| {
                for (label, value) in [
                    ("From position", &mut form.first),
                    ("To position", &mut form.last),
                    ("Random pick of", &mut form.random),
                ] {
                    ui.field(label).description("0: all").children(|ui| {
                        ui.number_input(value, 0..=100_000).w_fill();
                    });
                }
            });
            ui.row().w_fill().gap(12).items_center().children(|ui| {
                let orders = [
                    ("", "Same order"),
                    ("artist", "By artist"),
                    ("title", "By title"),
                    ("duration", "By length"),
                ];
                ui.select(&mut form.sort, &orders).aria_label("Order").w(160);
                ui.checkbox(&mut form.reverse, "Reversed");
            });
            let ready = !form.name.trim().is_empty() && form.name.trim() != source;
            if actions(ui, SLICE, "Create", ready) || (enter && ready) {
                ui.close_dialog(SLICE);
                let name = form.name.trim().to_owned();
                let args = form.args(&name, &source);
                shared.edit_then(ui, &name, args, format!("Created {name}"), |gui, ui, name| {
                    gui.open(ui, Source::Playlist(name));
                });
            }
        });
    }

    fn import(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let form = &mut self.import;
        ui.dialog(IMPORT).title("Import playlists").children(|ui| {
            for file in &form.files {
                ui.text(file.display()).muted().text_sm().truncate().w_fill();
            }
            if form.files.len() == 1 {
                let names = shared.playlist_names();
                let exists = names.iter().any(|name| name == form.name.trim());
                ui.field("Playlist").children(|ui| drop(ui.text_input(&mut form.name).w_fill()));
                if exists {
                    ui.text("This playlist exists: the tracks are added to it.").muted().text_sm();
                }
            }
            ui.checkbox(&mut form.replace, "Replace what is in the playlist now");
            ui.checkbox(&mut form.local_only, "Do not download tracks that are missing here");
            if actions(ui, IMPORT, "Import", form.files.len() != 1 || !form.name.trim().is_empty()) {
                let mut args = args!["import"];
                if form.files.len() == 1 {
                    args.push(format!("--playlist={}", form.name.trim()));
                }
                args.extend(form.replace.then(|| "--replace".into()));
                args.extend(form.local_only.then(|| "--no-download".into()));
                args.push("--".into());
                args.extend(form.files.iter().map(|file| file.to_string_lossy().into_owned()));
                shared.run(ui, "Import playlists", args);
            }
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

impl Browse {
    /// The "+" next to the list of playlists.
    pub fn playlists_menu(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let add = ui
            .button("New or import")
            .icon(IconName::Plus)
            .icon_only()
            .ghost()
            .small()
            .tooltip("New playlist, import, export")
            .response();
        ui.dropdown_menu(&add).children(|ui| {
            if ui.menu_item("New playlist…").icon(IconName::Plus).clicked() {
                shared.prompt(ui, "New playlist", "Name", "", "Create", |gui, ui, name| {
                    let args = args!["playlist", "create", "--", name.as_str()];
                    gui.shared.edit_then(ui, &name, args, format!("Created {name}"), |gui, ui, name| {
                        gui.open(ui, Source::Playlist(name));
                    });
                });
            }
            if ui.menu_item("Import files…").icon(IconName::Download).clicked() {
                let extensions = FORMATS.map(|(format, _)| format);
                let extensions = [extensions.as_slice(), &["m3u"]].concat();
                let dialog =
                    FileDialog::open_files().title("Import playlists").filter("Playlists", &extensions);
                shared.choose(ui, dialog, |gui, ui, files| gui.browse.ask_import(ui, files));
            }
            ui.submenu("Export all as").icon(IconName::Upload).children(|ui| {
                if let Some(format) = formats_menu(ui) {
                    let dialog = FileDialog::open_folder().title("Export all playlists to");
                    shared.choose(ui, dialog, move |gui, ui, folder| {
                        let folder = folder[0].to_string_lossy();
                        let args = args![
                            "export",
                            "--all",
                            format!("--format={format}"),
                            format!("--output={}/", folder.trim_end_matches('/'))
                        ];
                        gui.shared.act(ui, args, format!("Exported all playlists to {folder}"));
                    });
                }
            });
        });
    }

    fn ask_import(&mut self, ui: &mut Ui<'_>, files: Vec<PathBuf>) {
        let name = files[0].file_stem().map(|stem| stem.to_string_lossy().into_owned()).unwrap_or_default();
        self.forms.import = Import { files, name, ..Import::default() };
        ui.open_dialog(IMPORT);
    }

    pub fn dialogs(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        self.forms.merge(ui, shared);
        self.forms.slice(ui, shared);
        self.forms.import(ui, shared);
    }
}

fn rename(ui: &mut Ui<'_>, shared: &mut Shared, name: &str) {
    let old = name.to_owned();
    shared.prompt(ui, format!("Rename {name}"), "New name", name, "Rename", move |gui, ui, new| {
        let args = args!["playlist", "rename", "--", old.as_str(), new.as_str()];
        gui.shared.edit_then(ui, &new, args, format!("Renamed {old} to {new}"), move |gui, ui, new| {
            if gui.browse.source == Source::Playlist(old) {
                gui.open(ui, Source::Playlist(new));
            }
        });
    });
}

fn export(ui: &mut Ui<'_>, shared: &mut Shared, name: &str, format: &'static str) {
    let file = format!("{}.{format}", name.replace('/', "-"));
    let dialog = FileDialog::save_file().title(format!("Export {name}")).file_name(file);
    let name = name.to_owned();
    shared.choose(ui, dialog, move |gui, ui, files| {
        let file = files[0].to_string_lossy();
        let args =
            args!["export", format!("--format={format}"), format!("--output={file}"), "--", name.as_str()];
        gui.shared.act(ui, args, format!("Exported {name} to {file}"));
    });
}

fn formats_menu(ui: &mut Ui<'_>) -> Option<&'static str> {
    let mut chosen = None;
    for (format, text) in FORMATS {
        if ui.menu_item(text).clicked() {
            chosen = Some(format);
        }
    }
    chosen
}

/// Playlists to choose from, without `name`.
fn others(shared: &Shared, name: &str) -> Vec<(String, String)> {
    shared.playlist_options().into_iter().filter(|(other, _)| other != name).collect()
}

/// The buttons of a dialog. Closes it when it returns true.
fn actions(ui: &mut Ui<'_>, dialog: &str, confirm: &str, ready: bool) -> bool {
    let mut confirmed = false;
    ui.row().w_fill().gap(8).justify_end().children(|ui| {
        if ui.button("Cancel").outline().clicked() {
            ui.close_dialog(dialog);
        }
        confirmed = ui.button(confirm).primary().disabled(!ready).clicked();
    });
    if confirmed {
        ui.close_dialog(dialog);
    }
    confirmed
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
