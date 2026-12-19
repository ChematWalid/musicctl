//! Lyrics that are missing.

use cpui::{IconName, Ui};
use serde_json::Value;

use crate::args;
use crate::components::facts::facts;
use crate::components::loaded::loaded;
use crate::components::section::section;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::theme::{size, space};

#[derive(Default)]
pub struct Lyrics {
    result: Loaded<Value>,
    track: String,
    language: String,
}

impl Lyrics {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let about = "Looks online for lyrics with times, and puts them into the files.";
        section(ui, "Find lyrics", about, |ui| {
            ui.row().gap(space::SMALL).children(|ui| {
                let busy = self.result.loading;
                let find = ui.button("Find missing lyrics").icon(IconName::Download).primary();
                if find.disabled(busy).clicked() {
                    let args = args!["lyrics", "fix"];
                    shared.read_job(
                        ui,
                        "Find lyrics",
                        &mut self.result,
                        |g| &mut g.upkeep.lyrics.result,
                        args,
                    );
                }
                if ui.button("Only count").outline().disabled(busy).clicked() {
                    let args = args!["lyrics", "check"];
                    shared.read_job(
                        ui,
                        "Check lyrics",
                        &mut self.result,
                        |g| &mut g.upkeep.lyrics.result,
                        args,
                    );
                }
            });
            loaded(ui, &self.result, facts);
        });
        let about = "For a song without lyrics anywhere. Needs whisper.cpp and a model, see Settings. Slow.";
        section(ui, "Write lyrics down by listening", about, |ui| {
            ui.flow().w_fill().gap(space::SMALL).children(|ui| {
                ui.text_input(&mut self.track)
                    .placeholder("File, or part of its name")
                    .aria_label("Song")
                    .w(size::INPUT_NAMES);
                ui.text_input(&mut self.language)
                    .placeholder("Language, e.g. ar")
                    .aria_label("Language")
                    .w(size::INPUT_WORD);
                let title = format!("Transcribe {}", self.track.trim());
                let ready = !self.track.trim().is_empty() && !shared.jobs.runs(&title);
                if ui.button("Transcribe").icon(IconName::Mic).primary().disabled(!ready).clicked() {
                    let mut args = args!["lyrics"];
                    if !self.language.trim().is_empty() {
                        args.push(format!("--language={}", self.language.trim()));
                    }
                    args.extend(args!["--", "transcribe", self.track.trim()]);
                    shared.run(ui, title, args);
                }
            });
        });
    }
}
