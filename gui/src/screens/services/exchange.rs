//! Pushes to YouTube Music, and what changed on a service.

use cpui::{IconName, Ui};
use serde_json::Value;

use crate::args;
use crate::components::facts::facts;
use crate::components::loaded::loaded;
use crate::components::section::section;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::theme::{size, space};

/// Services whose playlists can be compared and pulled.
const REMOTES: [(&str, &str); 3] =
    [("ytmusic", "YouTube Music"), ("subsonic", "Subsonic / Navidrome"), ("jellyfin", "Jellyfin")];

/// Title of the job that pushes.
const PUSH: &str = "Push to YouTube Music";

#[derive(Default)]
pub struct Exchange {
    push: Vec<String>,
    remote: Remote,
    pull: Vec<String>,
    remove: bool,
    difference: Loaded<Value>,
}

struct Remote(&'static str);

impl Default for Remote {
    fn default() -> Self {
        Remote("ytmusic")
    }
}

impl Exchange {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let names = shared.playlist_options();
        let about = "“Push” sends your playlists to a service. “Pull” brings back what you changed there.";
        ui.text(about).muted().w_fill();
        let about = "Replaces these playlists there with the ones here. Metrolist then shows them too.";
        section(ui, "Push to YouTube Music", about, |ui| {
            ui.flow().w_fill().gap(space::SMALL).children(|ui| {
                ui.multi_combobox(&mut self.push, &names)
                    .placeholder("Choose playlists")
                    .aria_label("Playlists to push")
                    .w(size::INPUT_NAMES);
                let busy = shared.jobs.runs(PUSH);
                let chosen = ui.button("Push").icon(IconName::Upload).primary();
                let chosen = chosen.disabled(self.push.is_empty() || busy);
                let chosen = chosen.clicked().then(|| self.push.clone());
                let all = ui.button("Push all").outline().disabled(busy).clicked().then(|| args!["--all"]);
                if let Some(which) = chosen.or(all) {
                    let what = if which == ["--all"] { "all playlists".into() } else { which.join(", ") };
                    let args = if which == ["--all"] {
                        args!["push", "ytmusic", "--all"]
                    } else {
                        [args!["push", "ytmusic", "--"], which].concat()
                    };
                    let text = format!(
                        "Songs that you added only on YouTube Music are lost there, unless you pull first. \
                         This pushes {what}."
                    );
                    shared.ask(ui, "Push to YouTube Music?", text, "Push", move |gui, ui| {
                        gui.shared.run(ui, PUSH, args);
                    });
                }
            });
        });
        let about = "Brings changes made on the service back into your playlists.";
        section(ui, "Compare and pull", about, |ui| {
            let service = self.remote.0;
            ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
                ui.select(&mut self.remote.0, &REMOTES).aria_label("Service").w(size::INPUT_SERVICE);
                ui.multi_combobox(&mut self.pull, &names)
                    .placeholder("All linked playlists")
                    .aria_label("Playlists to pull")
                    .w(size::INPUT_NAMES);
                let one = self.pull.len() == 1;
                let compare = ui.button("Compare").icon(IconName::Eye).outline();
                let compare = compare.disabled(!one || self.difference.loading);
                if compare.tooltip("Choose one playlist to compare").clicked() {
                    let args = args!["diff", format!("--remote={service}"), "--", self.pull[0].as_str()];
                    let title = format!("Compare {} with {service}", self.pull[0]);
                    shared.read_job(
                        ui,
                        title,
                        &mut self.difference,
                        |g| &mut g.services.exchange.difference,
                        args,
                    );
                }
                let title = format!("Pull from {service}");
                let pull = ui.button("Pull").icon(IconName::Download).primary();
                if pull.disabled(shared.jobs.runs(&title)).clicked() {
                    let mut args = args!["pull"];
                    args.extend(self.remove.then(|| "--remove".into()));
                    args.extend(args!["--", service]);
                    args.extend(self.pull.iter().cloned());
                    if self.remove {
                        let text = "Songs that are gone there are also removed from your playlists here. \
                                    Each playlist's “More” menu can undo it.";
                        shared.ask(ui, "Pull and remove?", text, "Pull", move |gui, ui| {
                            gui.shared.run(ui, title, args);
                        });
                    } else {
                        shared.run(ui, title, args);
                    }
                }
            });
            ui.checkbox(&mut self.remove, "Also remove songs that were removed there");
            loaded(ui, &self.difference, facts);
        });
    }
}
