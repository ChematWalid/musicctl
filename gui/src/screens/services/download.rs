//! Syncs with the playlists that are followed, and downloads by link.

use cpui::{IconName, Ui};

use crate::args;
use crate::components::section::section;
use crate::state::shared::Shared;
use crate::theme::space;

#[derive(Default)]
pub struct Download {
    links: String,
}

impl Download {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let about = "Downloads new songs of the playlists you follow, and takes over their changes. \
                     You choose the sources in Settings.";
        section(ui, "Update from your sources", about, |ui| {
            ui.flow().gap(space::SMALL).children(|ui| {
                let all = ui.button("Sync everything").icon(IconName::Sync).primary();
                if all.disabled(shared.jobs.runs("Sync everything")).clicked() {
                    shared.run(ui, "Sync everything", args!["sync"]);
                }
                for (source, name) in [("spotify", "Spotify"), ("ytmusic", "YouTube Music")] {
                    let title = format!("Sync {name}");
                    let only = ui.button(format_args!("Only {name}")).outline();
                    if only.disabled(shared.jobs.runs(&title)).clicked() {
                        shared.run(ui, title, args!["sync", "--", source]);
                    }
                }
            });
        });
        section(ui, "Download playlists by link", "", |ui| {
            let links = ui.textarea(&mut self.links).multiline(2).placeholder("One Spotify link per line");
            links.aria_label("Playlist links").w_fill();
            let urls: Vec<_> = self.links.split_whitespace().map(str::to_owned).collect();
            let busy = shared.jobs.runs("Download playlists");
            let button = ui.button("Download").icon(IconName::Download).primary();
            if button.disabled(urls.is_empty() || busy).clicked() {
                shared.run(ui, "Download playlists", [args!["sync", "spotify", "--playlist"], urls].concat());
                self.links.clear();
            }
        });
    }
}
