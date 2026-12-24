//! Syncs with the playlists that are followed, and downloads by link.

use cpui::{IconName, Ui};

use crate::args;
use crate::components::section::section;
use crate::screens::previews;
use crate::state::activity::RunState;
use crate::state::shared::Shared;
use crate::theme::space;

#[derive(Default)]
pub struct Download {
    links: String,
    running: Option<u64>,
}

impl Download {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        update(ui, shared);
        self.clear_what_is_done(shared);
        if let Some(links) = shared.waiting.given_back(&args!["sync", "spotify", "--playlist"]) {
            self.links = links.join("\n");
        }
        section(ui, "Download playlists by link", "", |ui| {
            let links = ui.textarea(&mut self.links).multiline(2).placeholder("One Spotify link per line");
            links.aria_label("Playlist links").w_fill();
            let urls: Vec<_> = self.links.split_whitespace().map(str::to_owned).collect();
            let busy = shared.jobs.runs("Download playlists");
            let off = urls.is_empty() || busy;
            let args = [args!["sync", "spotify", "--playlist"], urls].concat();
            ui.row().gap(space::TIGHT).children(|ui| {
                if ui.button("Download").icon(IconName::Download).primary().disabled(off).clicked() {
                    self.running = Some(shared.sync(ui, "Download playlists", args.clone()));
                }
                previews::offer(ui, shared, "Download", &args, off);
            });
            previews::show(ui, shared, &args);
        });
    }

    fn clear_what_is_done(&mut self, shared: &Shared) {
        if self.running.is_some_and(|job| shared.goes_on(job)) {
            return;
        }
        let done = self.running.take().and_then(|job| shared.jobs.get(job));
        if done.is_some_and(|job| job.state() == RunState::Done) {
            self.links.clear();
        }
    }
}

/// Syncs with all sources, or with one.
fn update(ui: &mut Ui<'_>, shared: &mut Shared) {
    let about = "Downloads new songs of the playlists you follow, and takes over their changes. \
                     You choose them in Settings. If you chose none of YouTube Music, “Only YouTube Music” takes all \
                     playlists of your account.";
    section(ui, "Update from your sources", about, |ui| {
        let all = "Sync everything";
        let ways = [
            (all, all, args!["sync"]),
            ("Only Spotify", "Sync Spotify", args!["sync", "--", "spotify"]),
            ("Only YouTube Music", "Sync YouTube Music", args!["sync", "--", "ytmusic"]),
        ];
        ui.flow().gap(space::SMALL).children(|ui| {
            for (name, title, args) in &ways {
                ui.row().gap(space::TIGHT).children(|ui| {
                    let button = ui.button(name);
                    let button =
                        if *name == all { button.icon(IconName::Sync).primary() } else { button.outline() };
                    let busy = shared.jobs.runs(title);
                    if button.disabled(busy).clicked() {
                        shared.sync(ui, title, args.clone());
                    }
                    previews::offer(ui, shared, name, args, busy);
                });
            }
        });
        for (_, _, args) in &ways {
            previews::show(ui, shared, args);
        }
    });
}
