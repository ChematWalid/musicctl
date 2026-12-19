//! Players and devices that get copies of the playlists.

use cpui::{IconName, Ui};
use serde::Deserialize;

use crate::args;
use crate::components::loaded::loaded;
use crate::components::option_row::option_row;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;

#[derive(Default)]
pub struct Players {
    sinks: Loaded<Vec<Sink>>,
}

#[derive(Deserialize)]
struct Sink {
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
        if ui.button("Update all now").icon(IconName::Sync).primary().clicked() {
            shared.run(ui, "Update players", args!["players", "sync"]);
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
            shared.act_then(ui, args, done, |gui, _| gui.services.players.sinks.reload());
        }
    }
}
