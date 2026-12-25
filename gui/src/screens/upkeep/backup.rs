//! Backups of playlists and settings.

use cpui::{FileDialog, IconName, Ui};
use serde_json::Value;

use crate::args;
use crate::components::section::section;
use crate::state::job_report::report;
use crate::state::message::message;
use crate::state::shared::Shared;

/// Names the themes of the backup that this version cannot read.
fn tell_left_out(ui: &mut Ui<'_>, data: &Value) {
    let themes: Vec<_> =
        data["themes_not_used"].as_array().into_iter().flatten().filter_map(Value::as_str).collect();
    if !themes.is_empty() {
        let text =
            format!("{}. They are still in the backup: a newer musicctl may read them.", themes.join("; "));
        message(ui, "Some themes were not restored").warning().description(text).persistent();
    }
}

#[derive(Default)]
pub struct Backup {
    audio: bool,
    with_paths: bool,
}

impl Backup {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let about = "Playlists, pins, lyrics, settings and themes in one file. Never passwords.";
        section(ui, "Save a backup", about, |ui| {
            ui.checkbox(&mut self.audio, "Also the audio files (large)");
            let save = ui.button("Save to…").icon(IconName::Archive).primary();
            if save.disabled(shared.jobs.runs("Backup")).clicked() {
                let audio = self.audio;
                let dialog = FileDialog::open_folder().title("Save the backup in");
                shared.choose(ui, dialog, move |model, ui, folder| {
                    let mut args = args!["backup", format!("--output={}", folder[0].display())];
                    args.extend(audio.then(|| "--audio".into()));
                    model.shared.run(ui, "Backup", args);
                });
            }
        });
        let about = "Replaces playlists, pins, settings and themes with those of the backup. What is here now is \
                     saved first.";
        section(ui, "Restore a backup", about, |ui| {
            ui.checkbox(&mut self.with_paths, "Also use the folders of the backup");
            let choose = ui.button("Choose a backup…").icon(IconName::FolderOpen).outline();
            if choose.disabled(shared.jobs.runs("Restore")).clicked() {
                let with_paths = self.with_paths;
                let dialog = FileDialog::open_file().title("Restore a backup");
                shared.choose(ui, dialog, move |model, ui, files| {
                    let file = files[0].to_string_lossy().into_owned();
                    let mut args = args!["restore"];
                    args.extend(with_paths.then(|| "--with-paths".into()));
                    args.extend(args!["--", file.as_str()]);
                    let text = format!("Replaces your playlists, settings and themes with those in {file}.");
                    model.shared.ask(ui, "Restore this backup?", text, "Restore", |model, ui| {
                        model.shared.start(ui, "Restore", args, |model, ui, result| {
                            let data = result.as_ref().map_or(Value::Null, |it| it.data.clone());
                            report(model, ui, "Restore", result);
                            tell_left_out(ui, &data);
                        });
                    });
                });
            }
        });
    }
}
