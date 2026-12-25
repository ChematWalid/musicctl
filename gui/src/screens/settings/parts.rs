//! What is among the settings and no key of the config file, by the names that `musicctl config options` gives it.

use cpui::{Time, Ui};
use serde_json::Value;

use super::{accounts, library, phone, updates};
use crate::args;
use crate::components::counting_settings::{ALL, counting_settings};
use crate::components::daily_settings::{DailyChange, daily_settings};
use crate::components::offer_counting::no_counting;
use crate::state::config::flatten;
use crate::state::loaded::Loaded;
use crate::state::model::Model;
use crate::state::options::{Options, Setting};
use crate::state::setting_groups::Section;
use crate::state::window::WhenClosed;
use crate::theme::{grown, size};

type Draw = fn(&mut Ui<'_>, &mut Model, &mut Option<Time>);

const PARTS: [(&str, Draw); 13] = [
    ("closing", |ui, model, _| closing(ui, &mut model.window.state.when_closed)),
    ("counting", |ui, model, _| counting(ui, model)),
    ("daily", daily),
    ("folders", |ui, model, _| library::place(ui, model)),
    ("add_songs", |ui, model, _| library::adding(ui, model)),
    ("setup", |ui, model, _| library::guide(ui, model)),
    ("logins", |ui, model, _| accounts::logins(ui, model)),
    ("secrets", |ui, model, _| accounts::secrets(ui, model)),
    (PHONE, |ui, model, _| phone::switch(ui, model)),
    (PHONE_LOGIN, |ui, model, _| phone::login(ui, model)),
    (PHONE_APPS, |ui, model, _| phone::apps(ui, model)),
    ("updates", |ui, model, _| updates::version(ui, model)),
    ("other_values", |ui, model, _| others(ui, model)),
];
const PHONE: &str = "phone";
const PHONE_LOGIN: &str = "phone_login";
const PHONE_APPS: &str = "phone_apps";
/// What the way to the phone is.
const REACH: &str = "phone.reach";
/// Where the statistics take their plays from.
const HISTORY_SOURCE: &str = "history.source";
const COUNTED_PLAYERS: &str = "watch.players";
/// Rules of smart playlists have a page of their own.
const SMART: &str = "smart.";

/// Draws the part `name`; one that only a newer musicctl knows is not there.
pub fn part(ui: &mut Ui<'_>, model: &mut Model, time: &mut Option<Time>, name: &str) {
    if let Some((_, draw)) = PARTS.iter().find(|(known, _)| *known == name) {
        draw(ui, model, time);
    }
}

/// Whether `section` is about a phone that this system cannot have, or of which nothing is known yet.
pub fn is_hidden(model: &Model, section: &Section) -> bool {
    let needs_status = section.has(PHONE_LOGIN) || section.has(PHONE_APPS);
    match &model.phone.status.value {
        Some(status) => (needs_status || section.has(REACH)) && !status.possible && !status.running,
        None => needs_status,
    }
}

fn closing(ui: &mut Ui<'_>, when_closed: &mut Option<WhenClosed>) {
    let choices = [
        (None, "Ask while music plays"),
        (Some(WhenClosed::Stop), "Stop the music"),
        (Some(WhenClosed::Keep), "Keep playing"),
    ];
    let label = "When the GUI closes";
    ui.field(label).description("About music that you started here.").children(|ui| {
        let width = grown(&ui.theme(), size::INPUT_CHOICE);
        ui.select(when_closed, &choices).aria_label(label).w(width);
    });
}

fn counting(ui: &mut Ui<'_>, model: &mut Model) {
    let Model { shared, counting, daily, .. } = model;
    counting.follow(ui, shared);
    if daily.without_timer() {
        no_counting(ui);
        return;
    }
    let get = |key: &str| shared.options.value.as_ref()?.get(key);
    let source = get(HISTORY_SOURCE).and_then(|source| source.value.as_str()).unwrap_or(ALL);
    let players = get(COUNTED_PLAYERS).map(Setting::offered).unwrap_or_default();
    let players: Vec<_> = players.into_iter().map(|player| player.label.as_str()).collect();
    if let Some(on) = counting_settings(ui, &counting.service, &players, source, shared.editing) {
        counting.switch(ui, shared, on);
    }
}

fn daily(ui: &mut Ui<'_>, model: &mut Model, time: &mut Option<Time>) {
    let Model { shared, daily, .. } = model;
    match daily_settings(ui, daily, time) {
        Some(DailyChange::On(at)) => daily.turn_on(ui, shared, at),
        Some(DailyChange::Off) => daily.turn_off(ui, shared),
        None => {}
    }
}

/// The values of the config file that musicctl does not describe, such as those of a plugin.
fn others(ui: &mut Ui<'_>, model: &mut Model) {
    let Model { shared, settings, .. } = model;
    if settings.config.is_new() {
        let show = args!["config", "show"];
        shared.read(ui, &mut settings.config, |model| &mut model.settings.config, show);
    }
    let Some(options) = &shared.options.value else { return };
    let values = unknown(options, &settings.config);
    if values.is_empty() {
        return;
    }
    ui.text("Other values in the config file").font_medium();
    ui.text("musicctl does not know what they mean. They may be those of a plugin.").muted().w_fill();
    ui.description_list().children(|list| {
        for (key, value) in values {
            list.key(&key, |list| list.item(&key).text(value));
        }
    });
}

fn unknown(options: &Options, config: &Loaded<Value>) -> Vec<(String, String)> {
    let values = config.value.iter().flat_map(|config| flatten("", config));
    values.filter(|(key, _)| options.get(key).is_none() && !key.starts_with(SMART)).collect()
}
