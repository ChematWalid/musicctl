//! Pushes to YouTube Music, and what changed on a service.

use cpui::{IconName, Ui};
use serde_json::Value;

use crate::args;
use crate::components::facts::facts;
use crate::components::loaded::loaded;
use crate::components::playlist_field::playlist_sources;
use crate::components::section::section;
use crate::screens::previews;
use crate::state::loaded::Loaded;
use crate::state::options::pairs;
use crate::state::playlists::rename;
use crate::state::push::{AFTER, PRIVATE, PUSH, push_command};
use crate::state::shared::Shared;
use crate::theme::{grown, size, space};

pub struct Exchange {
    push: Vec<String>,
    /// Who can see new playlists there.
    privacy: String,
    /// The service to compare with and to pull from; empty until musicctl has said which there are.
    remote: String,
    pull: Vec<String>,
    remove: bool,
}

impl Default for Exchange {
    fn default() -> Self {
        Exchange {
            push: Vec::new(),
            privacy: PRIVATE.to_owned(),
            remote: String::new(),
            pull: Vec::new(),
            remove: false,
        }
    }
}

impl Exchange {
    pub fn rename(&mut self, old: &str, new: &str) {
        rename(self.push.iter_mut().chain(&mut self.pull), old, new);
    }

    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, difference: &mut Loaded<Value>) {
        let names = shared.playlist_names();
        let about = "“Push” sends your playlists to a service. “Pull” brings back what you changed there.";
        ui.text(about).muted().w_fill();
        let about = "Replaces these playlists there with the ones here.";
        section(ui, "Push to YouTube Music", about, |ui| self.push(ui, shared, &names));
        let about = "Brings changes made on the service back into your playlists.";
        section(ui, "Compare and pull", about, |ui| {
            let remotes = shared.lists().map(|lists| pairs(&lists.remotes)).unwrap_or_default();
            if !remotes.iter().any(|(name, _)| *name == self.remote) {
                self.remote = remotes.first().map(|(name, _)| name.clone()).unwrap_or_default();
            }
            ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
                let width = grown(&ui.theme(), size::INPUT_SERVICE);
                ui.select(&mut self.remote, &remotes).aria_label("Service").w(width);
                let width = grown(&ui.theme(), size::INPUT_NAMES);
                let (label, none) = ("Playlists to pull", "All linked playlists");
                playlist_sources(ui, label, none, &mut self.pull, &names, width);
                self.compare(ui, shared, difference);
                self.pull(ui, shared);
            });
            ui.checkbox(&mut self.remove, "Also remove songs that were removed there");
            previews::show(ui, shared, &self.pull_command());
            loaded(ui, difference, facts);
        });
    }

    /// The command for the chosen playlists, or for all of them.
    fn push_command(&self, all: bool) -> Vec<String> {
        push_command(self.to_push(all), &self.privacy)
    }

    /// Those with these names; none stands for all.
    fn to_push(&self, all: bool) -> &[String] {
        if all { &[] } else { &self.push }
    }

    fn push(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, names: &[String]) {
        let privacy = shared.lists().map(|lists| pairs(&lists.push_privacy)).unwrap_or_default();
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            let (label, none) = ("Playlists to push", "Choose playlists");
            let width = grown(&ui.theme(), size::INPUT_NAMES);
            playlist_sources(ui, label, none, &mut self.push, names, width);
            let width = grown(&ui.theme(), size::INPUT_CHOICE);
            ui.select(&mut self.privacy, &privacy).aria_label("Who can see new playlists").w(width);
            self.push_button(ui, shared, false);
            self.push_button(ui, shared, true);
        });
        let about = "Who can see it is set for playlists that are new there. The others stay as they are.";
        ui.text(about).muted().text_sm().w_fill();
        if !self.push.is_empty() {
            previews::show(ui, shared, &self.push_command(false));
        }
        previews::show(ui, shared, &self.push_command(true));
        if !shared.push.done.is_empty() && ui.button("Show the last push").outline().clicked() {
            ui.open_dialog(AFTER);
        }
    }

    fn push_button(&self, ui: &mut Ui<'_>, shared: &mut Shared, all: bool) {
        let (name, off) = if all { ("Push all", false) } else { ("Push", self.push.is_empty()) };
        let (args, off) = (self.push_command(all), off || shared.jobs.runs(PUSH));
        ui.row().gap(space::TIGHT).children(|ui| {
            let button = ui.button(name);
            let button = if all { button.outline() } else { button.icon(IconName::Upload).primary() };
            if button.disabled(off).clicked() {
                shared.ask_to_push(ui, self.to_push(all), &self.privacy);
            }
            previews::offer(ui, shared, name, &args, off);
        });
    }

    fn remote_name(&self, shared: &Shared) -> String {
        let mut remotes = shared.lists().into_iter().flat_map(|lists| &lists.remotes);
        remotes.find(|remote| remote.value == self.remote).map_or(self.remote.clone(), |it| it.label.clone())
    }

    fn compare(&self, ui: &mut Ui<'_>, shared: &mut Shared, difference: &mut Loaded<Value>) {
        let (one, service) = (self.pull.len() == 1, &self.remote);
        let compare = ui.button("Compare").icon(IconName::Eye).outline();
        let compare =
            compare.disabled(!one || service.is_empty() || difference.loading).focusable_when_disabled(true);
        if compare.tooltip("Choose one playlist to compare").clicked() {
            let args = args!["diff", format!("--remote={service}"), "--", self.pull[0].as_str()];
            let title = format!("Compare {} with {}", self.pull[0], self.remote_name(shared));
            shared.read_job(ui, title, difference, |model| &mut model.difference, args);
        }
    }

    fn pull_command(&self) -> Vec<String> {
        let mut args = args!["pull"];
        args.extend(self.remove.then(|| "--remove".into()));
        args.extend(args!["--", self.remote.as_str()]);
        args.extend(self.pull.iter().cloned());
        args
    }

    fn pull(&self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let title = format!("Pull from {}", self.remote_name(shared));
        let (args, off) = (self.pull_command(), self.remote.is_empty() || shared.jobs.runs(&title));
        ui.row().gap(space::TIGHT).children(|ui| {
            let pull = ui.button("Pull").icon(IconName::Download).primary().disabled(off).clicked();
            previews::offer(ui, shared, "Pull", &args, off);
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
