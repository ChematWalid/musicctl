//! Sending plays to profiles.

use cpui::{IconName, Ui};

use crate::args;
use crate::components::offer_counting::offer_counting;
use crate::components::remedy::remedies;
use crate::components::section::section;
use crate::state::problem::Action;
use crate::state::shared::Shared;
use crate::theme::space;

pub fn show(ui: &mut Ui<'_>, shared: &mut Shared) {
    let about = "Submits the songs you played since the last time to ListenBrainz and Last.fm.";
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
            remedies(ui, &[Action::Accounts]);
        });
    });
    let about = "Once it is counted what you listen to, your plays are sent while you listen.";
    section(ui, "Send plays as you listen", about, |ui| offer_counting(ui, shared.without_timers));
}
