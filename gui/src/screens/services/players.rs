//! Players and devices that get copies of the playlists.

use cpui::{IconName, Ui};
use serde::Deserialize;

use crate::args;
use crate::components::loaded::loaded;
use crate::components::option_row::option_row;
use crate::state::jobs::report;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;

#[derive(Default)]
pub struct Players {
    pub sinks: Loaded<Vec<Sink>>,
}

#[derive(Deserialize)]
pub struct Sink {
    name: String,
    enabled: bool,
    #[serde(default)]
    description: String,
}

impl Players {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        if self.sinks.is_new() {
            shared.read(ui, &mut self.sinks, |g| &mut g.services.players.sinks, args!["players"]);
        }
        let about = "Players and devices that get a copy of your playlists. Those that are on are updated \
                     after every change.";
        ui.text(about).muted().w_fill();
        let all = shared.jobs.runs("Update players");
        if ui.button("Update all now").icon(IconName::Sync).primary().disabled(all).clicked() {
            update(ui, shared, "Update players".into(), args!["players", "sync"]);
        }
        let mut switched = None;
        loaded(ui, &self.sinks, |ui, players| {
            for player in players {
                ui.key(&player.name, |ui| {
                    option_row(ui, &player.name, &player.description, |ui| {
                        let mut on = player.enabled;
                        let label = format!("Use {}", player.name);
                        if ui.switch(&mut on, "").aria_label(label).disabled(shared.editing).changed() {
                            switched = Some((player.name.clone(), on));
                        }
                        let title = format!("Update {}", player.name);
                        let button = ui.button("Update").outline().small();
                        let button = button.disabled(all || shared.jobs.runs(&title));
                        if button.aria_label(&title).clicked() {
                            let only = args!["players", "sync", format!("--only={}", player.name)];
                            update(ui, shared, title, only);
                        }
                    });
                });
            }
        });
        if let Some((name, on)) = switched {
            let done = format!("{name} is {}", if on { "on" } else { "off" });
            let args = args!["config", "set", "--", format!("sinks.{name}.enabled"), on.to_string()];
            shared.act_then(ui, args, done, |gui, _| gui.services.players.sinks.reload());
        }
    }
}

/// Copies the playlists to players, and names those that did not take them.
fn update(ui: &Ui<'_>, shared: &mut Shared, title: String, args: Vec<String>) {
    shared.start(ui, title.clone(), args, move |gui, ui, mut result| {
        if let Ok(envelope) = &mut result
            && let Some(sinks) = envelope.data["sinks"].as_object()
        {
            let failed: Vec<_> =
                sinks.iter().filter(|(_, ok)| **ok == false).map(|(name, _)| name.as_str()).collect();
            if !failed.is_empty() {
                let why = format!("Not updated: {}. Not installed, or not set up.", failed.join(", "));
                envelope.meta.warnings.push(why);
            }
        }
        report(gui, ui, &title, result);
    });
}
