//! Queries to begin with.

use cpui::Ui;

use crate::components::option_row::option_row;

pub(super) struct Example {
    pub(super) text: &'static str,
    /// What it does.
    about: &'static str,
    /// Whether it only shows something: then one click runs it.
    pub(super) harmless: bool,
}

pub(super) const EXAMPLES: [Example; 5] = [
    Example {
        text: "from library sort by plays limit 20",
        about: "The 20 songs you play most",
        harmless: true,
    },
    Example {
        text: "from library where plays:0 sort by added",
        about: "Songs you have never played, the newest first",
        harmless: true,
    },
    Example {
        text: "from library where plays:0 | add \"Never played\"",
        about: "Puts them into a playlist",
        harmless: false,
    },
    Example {
        text: "search love | play --background",
        about: "Plays every song about love",
        harmless: false,
    },
    Example {
        text: "playlist create Mix; from library where year>=2020 limit 20 | add Mix",
        about: "Makes a new playlist",
        harmless: false,
    },
];

/// Returns the one that was chosen. What changes or plays something is only to be written down, and read first.
pub(super) fn examples(ui: &mut Ui<'_>) -> Option<&'static Example> {
    let mut chosen = None;
    ui.column().w_fill().children(|ui| {
        for example in &EXAMPLES {
            let Example { text, about, harmless } = example;
            ui.key(text, |ui| {
                option_row(ui, about, text, |ui| {
                    let name = if *harmless { "Run" } else { "Write it" };
                    let button = ui.button(name).outline().small();
                    if button.aria_label(format_args!("{name}: {about}")).clicked() {
                        chosen = Some(example);
                    }
                });
            });
        }
    });
    chosen
}
