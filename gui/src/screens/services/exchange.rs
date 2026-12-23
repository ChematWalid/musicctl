//! Pushes to YouTube Music, and what changed on a service.

use cpui::{IconName, Ui};
use serde_json::Value;

use crate::args;
use crate::components::facts::facts;
use crate::components::loaded::loaded;
use crate::components::section::section;
use crate::screens::previews;
use crate::state::loaded::Loaded;
use crate::state::playlist_actions::PUSH;
use crate::state::shared::Shared;
use crate::theme::{size, space};

/// Services whose playlists can be compared and pulled.
const REMOTES: [(&str, &str); 3] =
    [("ytmusic", "YouTube Music"), ("subsonic", "Subsonic / Navidrome"), ("jellyfin", "Jellyfin")];

/// Playlists to choose from, as value and text.
type Names = [(String, String)];

#[derive(Default)]
pub struct Exchange {
    push: Vec<String>,
    privacy: &'static str,
    remote: &'static str,
    pull: Vec<String>,
    remove: bool,
}

impl Default for Exchange {
    fn default() -> Self {
        let (privacy, remote) = (PRIVACY[0].0, REMOTES[0].0);
        Exchange { push: Vec::new(), privacy, remote, pull: Vec::new(), remove: false }
    }
}

impl Exchange {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, difference: &mut Loaded<Value>) {
        let names = shared.playlist_options();
        let about = "“Push” sends your playlists to a service. “Pull” brings back what you changed there.";
        ui.text(about).muted().w_fill();
        let about = "Replaces these playlists there with the ones here. Metrolist then shows them too.";
        section(ui, "Push to YouTube Music", about, |ui| self.push(ui, shared, &names));
        let about = "Brings changes made on the service back into your playlists.";
        section(ui, "Compare and pull", about, |ui| {
            let service = self.remote;
            ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
                ui.select(&mut self.remote, &REMOTES).aria_label("Service").w(size::INPUT_SERVICE);
                ui.multi_combobox(&mut self.pull, &names)
                    .placeholder("All linked playlists")
                    .aria_label("Playlists to pull")
                    .w(size::INPUT_NAMES);
                self.compare(ui, shared, service, difference);
                self.pull(ui, shared, service);
            });
            ui.checkbox(&mut self.remove, "Also remove songs that were removed there");
            previews::show(ui, shared, &self.pull_command());
            loaded(ui, difference, facts);
        });
    }

    fn push(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, names: &Names) {
        ui.multi_combobox(&mut self.push, names)
            .placeholder("Choose playlists")
            .aria_label("Playlists to push")
            .w(size::INPUT_NAMES);
        let busy = shared.jobs.runs(PUSH);
        let chosen = ui.button("Push").icon(IconName::Upload).primary();
        let chosen = chosen.disabled(self.push.is_empty() || busy);
        let chosen = chosen.clicked().then(|| self.push.clone());
        let all = ui.button("Push all").outline().disabled(busy).clicked().then(Vec::new);
        if let Some(names) = chosen.or(all) {
            shared.push_playlists(ui, names);
        }
        args
    }

    fn push(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, names: &Names) {
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            ui.multi_combobox(&mut self.push, names)
                .placeholder("Choose playlists")
                .aria_label("Playlists to push")
                .w(size::INPUT_NAMES);
            ui.select(&mut self.privacy, &PRIVACY)
                .aria_label("Who can see new playlists")
                .w(size::INPUT_CHOICE);
            self.push_button(ui, shared, false);
            self.push_button(ui, shared, true);
        });
        let about = "Who can see it is set for playlists that are new there. The others stay as they are.";
        ui.text(about).muted().text_sm().w_fill();
        for all in [false, true] {
            previews::show(ui, shared, &self.push_command(all));
        }
    }

    fn push_button(&self, ui: &mut Ui<'_>, shared: &mut Shared, all: bool) {
        let (name, off) = if all { ("Push all", false) } else { ("Push", self.push.is_empty()) };
        let (args, off) = (self.push_command(all), off || shared.jobs.runs(PUSH));
        ui.row().gap(space::TIGHT).children(|ui| {
            let button = ui.button(name);
            let button = if all { button.outline() } else { button.icon(IconName::Upload).primary() };
            if button.disabled(off).clicked() {
                self.ask_to_push(ui, shared, all, args.clone());
            }
            previews::offer(ui, shared, name, &args, off);
        });
    }

    fn ask_to_push(&self, ui: &mut Ui<'_>, shared: &mut Shared, all: bool, args: Vec<String>) {
        let what = if all { "all playlists".into() } else { self.push.join(", ") };
        let seen = match self.privacy {
            "PUBLIC" => "Everybody can find those that are new there.",
            "UNLISTED" => "Who has the link can see those that are new there.",
            _ => "Only you can see those that are new there.",
        };
        let text = format!(
            "Songs that you added only on YouTube Music are lost there, unless you pull first. \
             This pushes {what}. {seen}"
        );
        shared.ask(ui, "Push to YouTube Music?", text, "Push", move |model, ui| {
            model.shared.run(ui, PUSH, args);
        });
    }

    fn compare(&self, ui: &mut Ui<'_>, shared: &mut Shared, service: &str, difference: &mut Loaded<Value>) {
        let one = self.pull.len() == 1;
        let compare = ui.button("Compare").icon(IconName::Eye).outline();
        let compare = compare.disabled(!one || difference.loading);
        if compare.tooltip("Choose one playlist to compare").clicked() {
            let args = args!["diff", format!("--remote={service}"), "--", self.pull[0].as_str()];
            let title = format!("Compare {} with {service}", self.pull[0]);
            shared.read_job(ui, title, difference, |model| &mut model.difference, args);
        }
    }

    fn pull_command(&self) -> Vec<String> {
        let mut args = args!["pull"];
        args.extend(self.remove.then(|| "--remove".into()));
        args.extend(args!["--", self.remote]);
        args.extend(self.pull.iter().cloned());
        args
    }

    fn pull(&self, ui: &mut Ui<'_>, shared: &mut Shared, service: &str) {
        let (title, args) = (format!("Pull from {service}"), self.pull_command());
        let busy = shared.jobs.runs(&title);
        ui.row().gap(space::TIGHT).children(|ui| {
            let pull = ui.button("Pull").icon(IconName::Download).primary().disabled(busy).clicked();
            previews::offer(ui, shared, "Pull", &args, busy);
            if pull && self.remove {
                let text = "Songs that are gone there are also removed from your playlists here. \
                            Each playlist's “More” menu can undo it.";
                shared.ask(ui, "Pull and remove?", text, "Pull", move |model, ui| {
                    model.shared.run(ui, title, args);
                });
            } else if pull {
                shared.run(ui, title, args);
            }
        });
    }
}
