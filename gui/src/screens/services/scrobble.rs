//! Sending plays to profiles.

use cpui::{IconName, Ui};

use crate::args;
use crate::components::section::section;
use crate::state::shared::Shared;
use crate::theme::space;

pub fn show(ui: &mut Ui<'_>, shared: &mut Shared) {
    let about = "Submits the songs you played since the last time to ListenBrainz and Last.fm. \
                 Set up the accounts in Settings.";
    section(ui, "Send plays to your profile", about, |ui| {
        ui.flow().gap(space::SMALL).children(|ui| {
            let all = shared.jobs.runs("Send plays");
            if ui.button("Send to all").icon(IconName::Upload).primary().disabled(all).clicked() {
                shared.run(ui, "Send plays", args!["scrobble"]);
            }
            for (target, name) in [("listenbrainz", "ListenBrainz"), ("lastfm", "Last.fm")] {
                let title = format!("Send plays to {name}");
                let only = ui.button(format_args!("Only {name}")).outline();
                if only.disabled(all || shared.jobs.runs(&title)).clicked() {
                    shared.run(ui, title, args!["scrobble", "--", target]);
                }
            }
        });
    });
    let about = "This runs outside this window. Start it in a terminal, stop it with Ctrl+C:";
    section(ui, "Send plays as you listen", about, |ui| {
        ui.text("musicctl watch").mono().selectable();
    });
}
