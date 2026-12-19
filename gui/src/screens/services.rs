//! Exchange with online services and other players.

use cpui::{IconName, Ui};
use serde::Deserialize;
use serde_json::Value;

use crate::args;
use crate::components::facts::facts;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;

/// Services whose playlists can be compared and pulled.
const REMOTES: [(&str, &str); 3] =
    [("ytmusic", "YouTube Music"), ("subsonic", "Subsonic / Navidrome"), ("jellyfin", "Jellyfin")];

#[derive(Default)]
pub struct Services {
    tab: Tab,
    links: String,
    push: Vec<String>,
    remote: Remote,
    pull: Vec<String>,
    remove: bool,
    difference: Loaded<Value>,
    players: Loaded<Vec<Sink>>,
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Tab {
    #[default]
    Sync,
    Exchange,
    Players,
    Scrobble,
}

struct Remote(&'static str);

impl Default for Remote {
    fn default() -> Self {
        Remote("ytmusic")
    }
}

#[derive(Deserialize)]
struct Sink {
    name: String,
    enabled: bool,
    #[serde(default)]
    description: String,
}

impl Services {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        header(ui, "Sync and services", "Keep your library, streaming services and players the same.");
        let tabs = [
            (Tab::Sync, "Download"),
            (Tab::Exchange, "Push and pull"),
            (Tab::Players, "Players"),
            (Tab::Scrobble, "Listening history"),
        ];
        ui.tabs(&mut self.tab, &tabs).line();
        ui.key(self.tab as u8, |ui| {
            ui.scroll().fill().gap(12).children(|ui| match self.tab {
                Tab::Sync => self.sync(ui, shared),
                Tab::Exchange => self.exchange(ui, shared),
                Tab::Players => self.players(ui, shared),
                Tab::Scrobble => scrobble(ui, shared),
            });
        });
    }

    fn sync(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.card().w_fill().children(|ui| {
            ui.heading("Update from your sources");
            let about = "Downloads new songs of the playlists you follow, and takes over their changes. \
                         You choose the sources in Settings.";
            ui.text(about).muted().w_fill();
            ui.flow().gap(8).children(|ui| {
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
        ui.card().w_fill().children(|ui| {
            ui.heading("Download playlists by link");
            let links = ui.textarea(&mut self.links).multiline(2).placeholder("One Spotify link per line");
            links.aria_label("Playlist links").w_fill();
            let urls: Vec<_> = self.links.split_whitespace().map(str::to_owned).collect();
            if ui.button("Download").icon(IconName::Download).primary().disabled(urls.is_empty()).clicked() {
                shared.run(ui, "Download playlists", [args!["sync", "--playlist"], urls].concat());
                self.links.clear();
            }
        });
    }

    fn exchange(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let names = shared.playlist_options();
        ui.card().w_fill().children(|ui| {
            ui.heading("Push to YouTube Music");
            let about = "Replaces these playlists there with the ones here. Metrolist then shows them too.";
            ui.text(about).muted().w_fill();
            ui.flow().w_fill().gap(8).children(|ui| {
                ui.multi_combobox(&mut self.push, &names)
                    .placeholder("Choose playlists")
                    .aria_label("Playlists to push")
                    .w(300);
                let chosen =
                    ui.button("Push").icon(IconName::Upload).primary().disabled(self.push.is_empty());
                let chosen = chosen.clicked().then(|| self.push.clone());
                let all = ui.button("Push all").outline().clicked().then(|| args!["--all"]);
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
                        gui.shared.run(ui, format!("Push {what}"), args);
                    });
                }
            });
        });
        ui.card().w_fill().children(|ui| {
            ui.heading("Compare and pull");
            ui.text("Brings changes made on the service back into your playlists.").muted().w_fill();
            let service = self.remote.0;
            ui.flow().w_fill().gap(8).items_center().children(|ui| {
                ui.select(&mut self.remote.0, &REMOTES).aria_label("Service").w(200);
                ui.multi_combobox(&mut self.pull, &names)
                    .placeholder("All linked playlists")
                    .aria_label("Playlists to pull")
                    .w(300);
                let one = self.pull.len() == 1;
                let compare = ui.button("Compare").icon(IconName::Eye).outline().disabled(!one);
                if compare.tooltip("Choose one playlist to compare").clicked() {
                    let args = args!["diff", format!("--remote={service}"), "--", self.pull[0].as_str()];
                    let title = format!("Compare {} with {service}", self.pull[0]);
                    shared.read_job(ui, title, &mut self.difference, |g| &mut g.services.difference, args);
                }
                if ui.button("Pull").icon(IconName::Download).primary().clicked() {
                    let mut args = args!["pull"];
                    args.extend(self.remove.then(|| "--remove".into()));
                    args.extend(args!["--", service]);
                    args.extend(self.pull.iter().cloned());
                    let title = format!("Pull from {service}");
                    if self.remove {
                        let text = "Tracks that are gone there are also removed from your playlists here. \
                                    Each playlist's “More” menu can undo it.";
                        shared.ask(ui, "Pull and remove?", text, "Pull", move |gui, ui| {
                            gui.shared.run(ui, title, args);
                        });
                    } else {
                        shared.run(ui, title, args);
                    }
                }
            });
            ui.checkbox(&mut self.remove, "Also remove tracks that were removed there");
            loaded(ui, &self.difference, facts);
        });
    }

    fn players(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        if self.players.is_new() {
            shared.read(ui, &mut self.players, |g| &mut g.services.players, args!["players"]);
        }
        let about = "Players and devices that get a copy of your playlists. Those that are on are updated \
                     after every change.";
        ui.text(about).muted().w_fill();
        if ui.button("Update all now").icon(IconName::Sync).primary().clicked() {
            shared.run(ui, "Update players", args!["players", "sync"]);
        }
        let mut switched = None;
        loaded(ui, &self.players, |ui, players| {
            for player in players {
                ui.key(&player.name, |ui| {
                    ui.row().w_fill().p(12).gap(12).items_center().bordered().rounded_md().children(|ui| {
                        ui.column().w_fill().gap(2).children(|ui| {
                            ui.text(&player.name).font_medium();
                            ui.text(&player.description).muted().text_sm().w_fill();
                        });
                        let mut on = player.enabled;
                        let label = format!("Use {}", player.name);
                        if ui.switch(&mut on, "").aria_label(label).disabled(shared.editing).changed() {
                            switched = Some((player.name.clone(), on));
                        }
                        let update = ui.button("Update").outline().small();
                        if update.aria_label(format_args!("Update {}", player.name)).clicked() {
                            let only = args!["players", "sync", format!("--only={}", player.name)];
                            shared.run(ui, format!("Update {}", player.name), only);
                        }
                    });
                });
            }
        });
        if let Some((name, on)) = switched {
            let done = format!("{name} is {}", if on { "on" } else { "off" });
            let args = args!["config", "set", "--", format!("sinks.{name}.enabled"), on.to_string()];
            shared.act_then(ui, args, done, |gui, _| gui.services.players.reload());
        }
    }
}

fn scrobble(ui: &mut Ui<'_>, shared: &mut Shared) {
    ui.card().w_fill().children(|ui| {
        ui.heading("Send plays to your profile");
        let about = "Submits the songs you played since the last time to ListenBrainz and Last.fm. \
                     Set up the accounts in Settings.";
        ui.text(about).muted().w_fill();
        ui.flow().gap(8).children(|ui| {
            if ui.button("Send to all").icon(IconName::Upload).primary().clicked() {
                shared.run(ui, "Send plays", args!["scrobble"]);
            }
            for (target, name) in [("listenbrainz", "ListenBrainz"), ("lastfm", "Last.fm")] {
                if ui.button(format_args!("Only {name}")).outline().clicked() {
                    shared.run(ui, format!("Send plays to {name}"), args!["scrobble", "--", target]);
                }
            }
        });
    });
    ui.card().w_fill().children(|ui| {
        ui.heading("Send plays as you listen");
        ui.text("This runs outside this window. Start it in a terminal, stop it with Ctrl+C:")
            .muted()
            .w_fill();
        ui.text("musicctl watch").mono().selectable();
    });
}
