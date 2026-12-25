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
    /// The number of the job, and the links that it downloads.
    running: Option<(u64, Vec<String>)>,
}

impl Download {
    pub fn has_links(&self) -> bool {
        !self.links.trim().is_empty()
    }

    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        update(ui, shared);
        self.clear_what_is_done(shared);
        if let Some(links) = shared.waiting.given_back(&args!["sync", "spotify", "--playlist"])
            && self.links.trim().is_empty()
        {
            self.links = links.join("\n");
        }
        section(ui, "Download playlists by link", "", |ui| {
            let links = ui.textarea(&mut self.links).multiline(2).placeholder("One Spotify link per line");
            links.aria_label("Playlist links").w_fill();
            let urls: Vec<_> = self.links.split_whitespace().map(str::to_owned).collect();
            let busy = self.running.is_some() || shared.jobs.runs("Download playlists");
            let off = urls.is_empty() || busy;
            let args = [args!["sync", "spotify", "--playlist"], urls.clone()].concat();
            ui.row().gap(space::TIGHT).children(|ui| {
                if ui.button("Download").icon(IconName::Download).primary().disabled(off).clicked() {
                    self.running = Some((shared.sync(ui, "Download playlists", args.clone()), urls));
                }
                previews::offer(ui, shared, "Download", &args, off);
            });
            previews::show(ui, shared, &args);
        });
    }

    /// Takes the links out that are downloaded. Others may have been typed meanwhile.
    fn clear_what_is_done(&mut self, shared: &Shared) {
        let Some((job, sent)) = self.running.take_if(|(job, _)| !shared.goes_on(*job)) else { return };
        if shared.jobs.get(job).is_some_and(|job| job.state() == RunState::Done) {
            let left = self.links.split_whitespace().filter(|link| !sent.iter().any(|it| it == link));
            self.links = left.collect::<Vec<_>>().join("\n");
        }
    }
}

/// Syncs with all sources, or with one.
fn update(ui: &mut Ui<'_>, shared: &mut Shared) {
    let about = "Downloads new songs of the playlists you follow, and takes over their changes. \
                     You choose them in Settings, Sync. If you chose none of YouTube Music, “Only YouTube Music” takes all \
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
