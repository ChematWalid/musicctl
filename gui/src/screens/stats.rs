//! What is in the library, and what was played.

use cpui::{IconName, Ui};
use serde_json::Value;

use crate::args;
use crate::components::facts::facts;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::stats::{play_history, ranking, stat_tiles};
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::theme::space;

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
            ui.scroll().fill().gap(space::LARGE).children(|ui| {
                loaded(ui, slot, |ui, value| match tab {
                    Tab::Overview => {
                        stat_tiles(ui, value);
                        ranking(ui, "Most played", &value["top_tracks"]);
                        ranking(ui, "Favourite artists", &value["top_artists"]);
                    }
                    Tab::Habits => {
                        stat_tiles(ui, &value["streaks"]);
                        ranking(ui, "By month", &value["trends"]);
                        ranking(ui, "Not played for a long time", &value["forgotten"]);
                    }
                    Tab::Library => {
                        ranking(ui, "Genres", &value["genres"]);
                        ranking(ui, "Decades", &value["decades"]);
                        ui.heading("How complete the files are");
                        facts(ui, &value["coverage"]);
                    }
                    Tab::History => play_history(ui, &value["plays"]),
                });
            });
        });
    }
}
