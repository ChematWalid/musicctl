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
                if ui.button("Sync everything").icon(IconName::Sync).primary().clicked() {
                    shared.run(ui, "Sync everything", args!["sync"]);
                }
                for (source, name) in [("spotify", "Spotify"), ("ytmusic", "YouTube Music")] {
                    if ui.button(format_args!("Only {name}")).outline().clicked() {
                        shared.run(ui, format!("Sync {name}"), args!["sync", "--", source]);
                    }
                }
            });
        });
        section(ui, "Download playlists by link", "", |ui| {
            let links = ui.textarea(&mut self.links).multiline(2).placeholder("One Spotify link per line");
            links.aria_label("Playlist links").w_fill();
            let urls: Vec<_> = self.links.split_whitespace().map(str::to_owned).collect();
            if ui.button("Download").icon(IconName::Download).primary().disabled(urls.is_empty()).clicked() {
                shared.run(ui, "Download playlists", [args!["sync", "--playlist"], urls].concat());
                self.links.clear();
            }
        });
    }
}
