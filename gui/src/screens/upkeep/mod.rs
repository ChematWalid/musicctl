//! Care for the files. One module per tab.

mod backup;
mod duplicates;
mod health;
mod lyrics;
mod plugins;
mod tags;

use cpui::Ui;

use self::backup::Backup;
use self::lyrics::Lyrics;
use self::tags::Tags;
use crate::components::header::header;
use crate::screens::refused::Listening;
use crate::state::shared::Shared;
use crate::state::upkeep;
use crate::theme::space;

#[derive(Default)]
pub struct Upkeep {
    tab: Tab,
    tags: Tags,
    lyrics: Lyrics,
    backup: Backup,
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Tab {
    #[default]
    Tags,
    Duplicates,
    Health,
    Lyrics,
    Backup,
    Plugins,
}

impl Upkeep {
    pub fn show_problems(&mut self) {
        self.tab = Tab::Health;
    }

    pub fn show_duplicates(&mut self) {
        self.tab = Tab::Duplicates;
    }

    pub fn show(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        data: &mut upkeep::Upkeep,
        listening: &mut Listening<'_>,
    ) {
        header(ui, "Maintenance", "Keep the files and playlists in good order.");
        let tabs = [
            (Tab::Tags, "Tags"),
            (Tab::Duplicates, "Duplicates"),
            (Tab::Health, "Problems"),
            (Tab::Lyrics, "Lyrics"),
            (Tab::Backup, "Backup"),
            (Tab::Plugins, "Plugins"),
        ];
        ui.tabs(&mut self.tab, &tabs).line();
        ui.key(self.tab as u8, |ui| {
            ui.scroll().fill().gap(space::MEDIUM).children(|ui| match self.tab {
                Tab::Tags => self.tags.show(ui, shared),
                Tab::Duplicates => duplicates::show(ui, shared, &mut data.duplicates),
                Tab::Health => health::show(ui, shared, &mut data.health, listening),
                Tab::Lyrics => self.lyrics.show(ui, shared, &mut data.lyrics),
                Tab::Backup => self.backup.show(ui, shared),
                Tab::Plugins => plugins::show(ui, shared, &mut data.plugins),
            });
        });
    }
}
