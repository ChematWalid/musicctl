//! Care for the files: tags, duplicates, problems, lyrics, backups and plugins.

use cpui::{FileDialog, IconName, Ui};
use serde::Deserialize;
use serde_json::{Map, Value};

use crate::args;
use crate::components::facts::facts;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::problem::problem;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::text::scalar;

#[derive(Default)]
pub struct Upkeep {
    tab: Tab,
    overwrite: bool,
    duplicates: Loaded<Duplicates>,
    health: Loaded<Health>,
    lyrics: Loaded<Value>,
    track: String,
    language: String,
    plugins: Loaded<Value>,
    audio: bool,
    with_paths: bool,
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Tab {
    #[default]
    Tags,
    Duplicates,
    Health,
    Lyrics,
    Backup,
    Plugins,
}

#[derive(Deserialize)]
struct Duplicates {
    groups: Vec<Group>,
    /// The files that took the place of others; empty after a look without a merge.
    merged: Map<String, Value>,
    trash: String,
    failed: Vec<Value>,
}

#[derive(Deserialize)]
struct Group {
    keep: String,
    others: Vec<String>,
}

#[derive(Deserialize)]
struct Health {
    findings: Vec<Finding>,
}

fn check(ui: &Ui<'_>, shared: &mut Shared, slot: &mut Loaded<Health>) {
    shared.read_job(ui, "Look for problems", slot, |g| &mut g.upkeep.health, args!["doctor"]);
}

#[derive(Deserialize)]
struct Finding {
    severity: String,
    message: String,
    #[serde(default)]
    fixable: bool,
}

impl Upkeep {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        header(ui, "Maintenance", "Keep the files and playlists in good order.");
        let tabs = [
            (Tab::Tags, "Tags"),
            (Tab::Duplicates, "Duplicates"),
            (Tab::Health, "Problems"),
            (Tab::Lyrics, "Lyrics"),
            (Tab::Backup, "Backup"),
            (Tab::Plugins, "Plugins"),
        ];
        ui.tabs(&mut self.tab, &tabs).line();
        ui.key(self.tab as u8, |ui| {
            ui.scroll().fill().gap(12).children(|ui| match self.tab {
                Tab::Tags => self.tags(ui, shared),
                Tab::Duplicates => self.duplicates(ui, shared),
                Tab::Health => self.health(ui, shared),
                Tab::Lyrics => self.lyrics(ui, shared),
                Tab::Backup => self.backup(ui, shared),
                Tab::Plugins => self.plugins(ui, shared),
            });
        });
    }

    fn tags(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.text("These change the tags inside your audio files, and cannot be undone.").muted().w_fill();
        for (action, title, about) in [
            ("genres", "Genres", "Looks up missing genres on MusicBrainz and Last.fm."),
            ("clean", "Titles, albums and years", "Takes “(Official Video)” and the like out of titles."),
            ("cover", "Covers", "Puts missing album covers into the files."),
            ("gain", "Volume", "Measures the files, so that players can play them equally loud."),
        ] {
            ui.key(action, |ui| {
                ui.row().w_fill().p(12).gap(12).items_center().bordered().rounded_md().children(|ui| {
                    ui.column().w_fill().gap(2).children(|ui| {
                        ui.text(title).font_medium();
                        ui.text(about).muted().text_sm().w_fill();
                    });
                    if ui.button("Start").outline().aria_label(format_args!("Start: {title}")).clicked() {
                        let mut args = args!["tag", action];
                        let replace = self.overwrite && matches!(action, "genres" | "gain");
                        args.extend(replace.then(|| "--overwrite".into()));
                        let what = if replace { "Also replaces the values that are there." } else { "" };
                        let text = format!("{about} It writes into your audio files. {what}");
                        shared.ask(
                            ui,
                            format!("{title}: change the files?"),
                            text,
                            "Start",
                            move |gui, ui| {
                                gui.shared.run(ui, format!("Tags: {title}"), args);
                            },
                        );
                    }
                });
            });
        }
        ui.checkbox(&mut self.overwrite, "Genres and volume: also replace the values that are there");
    }

    fn duplicates(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let about = "Finds files with the same recording. Merging keeps the best one in every playlist and \
                     moves the others to a trash folder.";
        ui.text(about).muted().w_fill();
        let found = self.duplicates.value.as_ref().filter(|found| found.merged.is_empty());
        let groups = found.map_or(0, |found| found.groups.len());
        ui.row().gap(8).children(|ui| {
            let find = ui.button("Look for duplicates").icon(IconName::Search).primary();
            if find.disabled(self.duplicates.loading).clicked() {
                find_duplicates(ui, shared, &mut self.duplicates, args!["duplicates"]);
            }
            if groups > 0 && ui.button("Merge all…").icon(IconName::GitMerge).outline().clicked() {
                let text = "Keeps one file of each group, the one named first. The others go to a trash \
                            folder, and playlists use the file that stays.";
                shared.ask(ui, "Merge duplicates?", text, "Merge", |gui, ui| {
                    let slot = &mut gui.upkeep.duplicates;
                    find_duplicates(ui, &mut gui.shared, slot, args!["duplicates", "--merge"]);
                });
            }
        });
        loaded(ui, &self.duplicates, |ui, found| {
            for failed in &found.failed {
                problem(ui, &format!("Not merged: {}", scalar(failed).unwrap_or_else(|| failed.to_string())));
            }
            if !found.merged.is_empty() {
                let count = found.merged.len();
                let files = if count == 1 { "1 file was" } else { &format!("{count} files were") };
                let text = format!("{files} merged. What was replaced is in {}.", found.trash);
                ui.text(text).w_fill().selectable();
                return;
            }
            if found.groups.is_empty() {
                ui.empty("No duplicates").icon(IconName::Success);
            }
            for (i, group) in found.groups.iter().enumerate() {
                ui.key(i, |ui| {
                    ui.column().w_fill().p(12).gap(4).bordered().rounded_md().children(|ui| {
                        ui.text(format_args!("Keep: {}", group.keep)).truncate().w_fill();
                        for other in &group.others {
                            ui.text(format_args!("Same: {other}")).muted().truncate().w_fill();
                        }
                    });
                });
            }
        });
    }

    fn health(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.text("Checks the programs, files, links and playlists that musicctl needs.").muted().w_fill();
        let fixable = self.health.value.iter().flat_map(|h| &h.findings).filter(|f| f.fixable).count();
        ui.row().gap(8).children(|ui| {
            let slot = &mut self.health;
            if ui.button("Check").icon(IconName::Search).primary().disabled(slot.loading).clicked() {
                check(ui, shared, slot);
            }
            if fixable > 0
                && ui.button(format_args!("Fix {fixable}…")).icon(IconName::Wrench).outline().clicked()
            {
                let text = "Repairs what can be repaired. Changes to playlists can be undone.";
                shared.ask(ui, "Fix problems?", text, "Fix", |gui, ui| {
                    gui.upkeep.health.begin();
                    // Its findings are those from before the repair: look again.
                    gui.shared.start(ui, "Fix problems", args!["doctor", "--fix"], |gui, ui, result| {
                        crate::state::jobs::report(gui, ui, "Fix problems", result);
                        check(ui, &mut gui.shared, &mut gui.upkeep.health);
                    });
                });
            }
        });
        loaded(ui, &self.health, |ui, health| {
            if health.findings.is_empty() {
                ui.empty("No problems").icon(IconName::Success);
            }
            for (i, finding) in health.findings.iter().enumerate() {
                ui.key(i, |ui| {
                    let alert = ui.alert(&finding.message);
                    let alert = match finding.severity.as_str() {
                        "error" => alert.danger(),
                        "warning" => alert.warning(),
                        _ => alert,
                    };
                    if finding.fixable {
                        alert.title("Can be fixed here");
                    }
                });
            }
        });
    }

    fn lyrics(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.card().w_fill().children(|ui| {
            ui.heading("Find lyrics");
            ui.text("Looks online for lyrics with times, and puts them into the files.").muted().w_fill();
            ui.row().gap(8).children(|ui| {
                if ui.button("Find missing lyrics").icon(IconName::Download).primary().clicked() {
                    let args = args!["lyrics", "fix"];
                    shared.read_job(ui, "Find lyrics", &mut self.lyrics, |g| &mut g.upkeep.lyrics, args);
                }
                if ui.button("Only count").outline().clicked() {
                    let args = args!["lyrics", "check"];
                    shared.read_job(ui, "Check lyrics", &mut self.lyrics, |g| &mut g.upkeep.lyrics, args);
                }
            });
            loaded(ui, &self.lyrics, facts);
        });
        ui.card().w_fill().children(|ui| {
            ui.heading("Write lyrics down by listening");
            let about =
                "For a song without lyrics anywhere. Needs whisper.cpp and a model, see Settings. Slow.";
            ui.text(about).muted().w_fill();
            ui.flow().w_fill().gap(8).children(|ui| {
                ui.text_input(&mut self.track)
                    .placeholder("File, or part of its name")
                    .aria_label("Song")
                    .w(300);
                ui.text_input(&mut self.language)
                    .placeholder("Language, e.g. ar")
                    .aria_label("Language")
                    .w(160);
                let ready = !self.track.trim().is_empty();
                if ui.button("Transcribe").icon(IconName::Mic).primary().disabled(!ready).clicked() {
                    let mut args = args!["lyrics"];
                    if !self.language.trim().is_empty() {
                        args.push(format!("--language={}", self.language.trim()));
                    }
                    args.extend(args!["--", "transcribe", self.track.trim()]);
                    shared.run(ui, format!("Transcribe {}", self.track.trim()), args);
                }
            });
        });
    }

    fn backup(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.card().w_fill().children(|ui| {
            ui.heading("Save a backup");
            ui.text("Playlists, pins, lyrics and settings in one file. Never passwords.").muted().w_fill();
            ui.checkbox(&mut self.audio, "Also the audio files (large)");
            if ui.button("Save to…").icon(IconName::Archive).primary().clicked() {
                let audio = self.audio;
                let dialog = FileDialog::open_folder().title("Save the backup in");
                shared.choose(ui, dialog, move |gui, ui, folder| {
                    let mut args = args!["backup", format!("--output={}", folder[0].display())];
                    args.extend(audio.then(|| "--audio".into()));
                    gui.shared.run(ui, "Backup", args);
                });
            }
        });
        ui.card().w_fill().children(|ui| {
            ui.heading("Restore a backup");
            let about = "Replaces playlists, pins and settings with those of the backup. What is here now is \
                         saved first.";
            ui.text(about).muted().w_fill();
            ui.checkbox(&mut self.with_paths, "Also use the folders of the backup");
            if ui.button("Choose a backup…").icon(IconName::FolderOpen).outline().clicked() {
                let with_paths = self.with_paths;
                let dialog = FileDialog::open_file().title("Restore a backup");
                shared.choose(ui, dialog, move |gui, ui, files| {
                    let file = files[0].to_string_lossy().into_owned();
                    let mut args = args!["restore"];
                    args.extend(with_paths.then(|| "--with-paths".into()));
                    args.extend(args!["--", file.as_str()]);
                    let text = format!("Replaces your playlists and settings with those in {file}.");
                    gui.shared.ask(ui, "Restore this backup?", text, "Restore", |gui, ui| {
                        gui.shared.run(ui, "Restore", args);
                    });
                });
            }
        });
    }

    fn plugins(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        if self.plugins.is_new() {
            shared.read(ui, &mut self.plugins, |g| &mut g.upkeep.plugins, args!["plugins"]);
        }
        ui.text("Python files in this folder add commands, sources and players.").muted().w_fill();
        loaded(ui, &self.plugins, facts);
    }
}

fn find_duplicates(ui: &Ui<'_>, shared: &mut Shared, slot: &mut Loaded<Duplicates>, args: Vec<String>) {
    shared.read_job(ui, "Look for duplicates", slot, |gui| &mut gui.upkeep.duplicates, args);
}
