//! After the last chapter, or instead of all: where plays come from that musicctl did not count.

use cpui::{IconName, Ui};

use super::{headline, room, words};
use crate::components::offer_counting::offer_counting;
use crate::components::remedy::remedies;
use crate::state::problem::Action;
use crate::state::shared::Shared;
use crate::state::year::{IMPORT, Review};
use crate::theme::space;

/// Where Spotify sends its users their history from.
const PRIVACY: &str = "https://www.spotify.com/account/privacy/";

pub fn earlier(ui: &mut Ui<'_>, shared: &mut Shared, review: &Review) {
    let room = room(ui, shared);
    words(ui, room, |ui| {
        let empty = review.chapters.is_empty();
        let title = if empty { "Nothing to tell yet" } else { "Did you listen on Spotify before?" };
        headline(ui, title);
        if empty {
            ui.text(format_args!("There are too few plays of {}.", review.year)).w_fill();
            match review.action {
                Action::CountPlays => offer_counting(ui, shared.without_timers),
                action => remedies(ui, &[action]),
            }
        }
        let how = "Your plays from there can be added, for this year and those before. Ask Spotify for your \
                   “Extended streaming history” on its privacy page. It comes by mail, often after some \
                   days. Then choose the file here, as it came. musicctl takes only the songs and their \
                   times from it, and everything stays on this computer.";
        ui.text(how).w_fill();
        ui.flow().w_fill().gap(space::SMALL).children(|ui| {
            let import = ui.button("Choose the file…").icon(IconName::Upload).primary();
            if import.disabled(shared.jobs.runs(IMPORT)).clicked() {
                shared.import_plays(ui);
            }
            if ui.button("Open Spotify's privacy page").icon(IconName::ExternalLink).outline().clicked() {
                shared.open_url(ui, PRIVACY.to_owned());
            }
        });
    });
}
