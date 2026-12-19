//! What is in the library, and what was played.

use cpui::{Align, IconName, TableColumn, Ui};
use serde_json::Value;

use crate::args;
use crate::components::facts::facts;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::plain_table::plain_table;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::text::{scalar, words};

#[derive(Default)]
pub struct Stats {
    tab: Tab,
    overview: Loaded<Value>,
    sections: Loaded<Value>,
    history: Loaded<Value>,
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Tab {
    #[default]
    Overview,
    Habits,
    Library,
    History,
}

impl Stats {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.row().w_fill().items_start().children(|ui| {
            ui.column().w_fill().children(|ui| {
                header(ui, "Statistics", "Your library and your listening in numbers.");
            });
            if ui.button("Refresh").icon(IconName::Refresh).outline().clicked() {
                (self.overview, self.sections, self.history) = Default::default();
            }
        });
        let tabs = [
            (Tab::Overview, "Overview"),
            (Tab::Habits, "Habits"),
            (Tab::Library, "Library"),
            (Tab::History, "Recently played"),
        ];
        ui.tabs(&mut self.tab, &tabs).line();
        let slot = match self.tab {
            Tab::Overview => &mut self.overview,
            Tab::Habits | Tab::Library => &mut self.sections,
            Tab::History => &mut self.history,
        };
        if slot.is_new() {
            match self.tab {
                Tab::Overview => shared.read(ui, slot, |g| &mut g.stats.overview, args!["stats"]),
                Tab::Habits | Tab::Library => {
                    shared.read(ui, slot, |g| &mut g.stats.sections, args!["stats", "all"]);
                }
                Tab::History => {
                    shared.read(ui, slot, |g| &mut g.stats.history, args!["history", "--limit=200"]);
                }
            }
        }
        let tab = self.tab;
        ui.key(tab as u8, |ui| {
            ui.scroll().fill().gap(16).children(|ui| {
                loaded(ui, slot, |ui, value| match tab {
                    Tab::Overview => {
                        tiles(ui, value);
                        rows(ui, "Most played", &value["top_tracks"]);
                        rows(ui, "Favourite artists", &value["top_artists"]);
                    }
                    Tab::Habits => {
                        tiles(ui, &value["streaks"]);
                        rows(ui, "By month", &value["trends"]);
                        rows(ui, "Not played for a long time", &value["forgotten"]);
                    }
                    Tab::Library => {
                        rows(ui, "Genres", &value["genres"]);
                        rows(ui, "Decades", &value["decades"]);
                        ui.heading("How complete the files are");
                        facts(ui, &value["coverage"]);
                    }
                    Tab::History => plays(ui, &value["plays"]),
                });
            });
        });
    }
}

/// The plain values of `value`, large.
fn tiles(ui: &mut Ui<'_>, value: &Value) {
    let Some(map) = value.as_object() else { return };
    ui.grid(170).w_fill().gap(12).children(|ui| {
        for (key, value) in map {
            let Some(text) = scalar(value) else { continue };
            ui.key(key, |ui| {
                ui.column().w_fill().p(12).gap(4).bordered().rounded_md().children(|ui| {
                    ui.text(words(key)).muted().text_sm();
                    ui.text(&text).font_semibold().truncate().w_fill().tooltip(&text);
                });
            });
        }
    });
}

/// The newest plays, with their time to the minute.
fn plays(ui: &mut Ui<'_>, value: &Value) {
    ui.heading("Newest first");
    let plays = value.as_array().map_or(&[][..], Vec::as_slice);
    if plays.is_empty() {
        ui.text("Nothing here yet.").muted();
        return;
    }
    let text = |play: &Value, key: &str| play[key].as_str().unwrap_or_default().to_owned();
    let when = |play: &Value| text(play, "played_at").chars().take(16).collect::<String>().replace('T', " ");
    let cells: Vec<_> = plays
        .iter()
        .map(|play| vec![when(play), text(play, "title"), text(play, "artist"), text(play, "player")])
        .collect();
    let columns = [
        TableColumn::new("When").w(150),
        TableColumn::new("Title").w_fill(),
        TableColumn::new("Artist").w_fill(),
        TableColumn::new("Player").w(90),
    ];
    plain_table(ui, &columns, &cells);
}

/// A list of objects as a table, with their keys as columns.
fn rows(ui: &mut Ui<'_>, title: &str, value: &Value) {
    ui.heading(title);
    let items = value.as_array().map_or(&[][..], Vec::as_slice);
    let Some(first) = items.first().and_then(Value::as_object) else {
        ui.text("Nothing here yet.").muted();
        return;
    };
    let keys: Vec<_> =
        first.iter().filter(|(_, v)| !v.is_array() && !v.is_object()).map(|(k, _)| k).collect();
    let titles: Vec<_> = keys.iter().map(|key| words(key)).collect();
    let columns: Vec<_> = keys
        .iter()
        .zip(&titles)
        .map(|(key, title)| match first[*key].is_number() {
            true => TableColumn::new(title).w(110).align(Align::End),
            false => TableColumn::new(title).w_fill(),
        })
        .collect();
    let cell = |item: &Value, key: &String| match scalar(&item[key]) {
        Some(text) if !text.is_empty() => text,
        _ => "—".into(),
    };
    let cells: Vec<Vec<_>> =
        items.iter().map(|item| keys.iter().map(|key| cell(item, key)).collect()).collect();
    ui.key(title, |ui| plain_table(ui, &columns, &cells));
}
