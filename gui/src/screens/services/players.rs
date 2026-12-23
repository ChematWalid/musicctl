//! Players and devices that get copies of the playlists.

use cpui::{IconName, Ui};

use crate::args;
use crate::components::loaded::loaded;
use crate::components::option_row::option_row;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::state::sinks::Sink;

pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, sinks: &mut Loaded<Vec<Sink>>) {
    if sinks.is_new() {
        shared.read(ui, sinks, |model| &mut model.sinks, args!["players"]);
    }
    let about = "Players and devices that get a copy of your playlists. Those that are on are updated \
                 after every change.";
    ui.text(about).muted().w_fill();
    let all = shared.jobs.runs("Update players");
    if ui.button("Update all now").icon(IconName::Sync).primary().disabled(all).clicked() {
        shared.update_sinks(ui, "Update players".into(), args!["players", "sync"]);
    }
    let mut switched = None;
    loaded(ui, sinks, |ui, players| {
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
                        shared.update_sinks(ui, title, only);
                    }
                });
            });
        }
    });
    if let Some((name, on)) = switched {
        let done = format!("{name} is {}", if on { "on" } else { "off" });
        shared.switch_sink(ui, &name, on, done);
    }
}
