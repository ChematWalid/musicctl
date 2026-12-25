//! Lyrics that are missing.

use cpui::{IconName, Ui};
use serde_json::Value;

use crate::args;
use crate::components::facts::facts;
use crate::components::loaded::loaded;
use crate::components::section::section;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::theme::{grown, size, space};

#[derive(Default)]
pub struct Lyrics {
    track: String,
    language: String,
}

impl Lyrics {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, slot: &mut Loaded<Value>) {
        let about = "Looks online for lyrics with times, and puts them into the files.";
        section(ui, "Find lyrics", about, |ui| {
            ui.row().gap(space::SMALL).children(|ui| {
                let busy = slot.loading;
                let find = ui.button("Find missing lyrics").icon(IconName::Download).primary();
                if find.disabled(busy).clicked() {
                    shared.look_after_lyrics(ui, slot, "Find lyrics", "fix");
                }
                if ui.button("Only count").outline().disabled(busy).clicked() {
                    shared.look_after_lyrics(ui, slot, "Check lyrics", "check");
                }
            });
            loaded(ui, slot, facts);
        });
        let about = "For a song without lyrics anywhere. Needs whisper.cpp and a model, see Settings, Lyrics and tags. Slow.";
        section(ui, "Write lyrics down by listening", about, |ui| self.transcribe(ui, shared));
    }

    fn transcribe(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.flow().w_fill().gap(space::SMALL).children(|ui| {
            let [song, language] =
                [size::INPUT_NAMES, size::INPUT_WORD].map(|width| grown(&ui.theme(), width));
            let input = ui.text_input(&mut self.track).placeholder("File, or part of its name");
            input.aria_label("Song").w(song);
            let input = ui.text_input(&mut self.language).placeholder("Language, e.g. ar");
            input.aria_label("Language").w(language);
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
    }
}
