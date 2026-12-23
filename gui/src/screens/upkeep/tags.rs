//! Tags inside the audio files.

use cpui::Ui;

use crate::args;
use crate::components::option_row::option_row;
use crate::state::shared::Shared;

#[derive(Default)]
pub struct Tags {
    overwrite: bool,
}

impl Tags {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.text("These change the tags inside your audio files, and cannot be undone.").muted().w_fill();
        for (action, title, about) in [
            ("genres", "Genres", "Looks up missing genres on MusicBrainz and Last.fm."),
            ("clean", "Titles, albums and years", "Takes “(Official Video)” and the like out of titles."),
            ("cover", "Covers", "Puts missing album covers into the files."),
            ("gain", "Volume", "Measures the files, so that players can play them equally loud."),
        ] {
            ui.key(action, |ui| {
                option_row(ui, title, about, |ui| {
                    let job = format!("Tags: {title}");
                    let start = ui.button("Start").outline().aria_label(format_args!("Start: {title}"));
                    if start.disabled(shared.jobs.runs(&job)).clicked() {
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
                            move |model, ui| {
                                model.shared.run(ui, job, args);
                            },
                        );
                    }
                });
            });
        }
        ui.checkbox(&mut self.overwrite, "Genres and volume: also replace the values that are there");
    }
}
