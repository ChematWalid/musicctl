//! Care for the files. One module per tab.

mod backup;
mod duplicates;
mod health;
mod lyrics;
mod plugins;
mod tags;

use cpui::Ui;

use self::backup::Backup;
use self::duplicates::Duplicates;
use self::health::Health;
use self::lyrics::Lyrics;
use self::plugins::Plugins;
use self::tags::Tags;
use crate::components::header::header;
use crate::state::shared::Shared;
use crate::theme::space;

#[derive(Default)]
pub struct Upkeep {
    tab: Tab,
    tags: Tags,
    duplicates: Duplicates,
    health: Health,
    lyrics: Lyrics,
    backup: Backup,
    plugins: Plugins,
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
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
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
                Tab::Duplicates => self.duplicates.show(ui, shared),
                Tab::Health => self.health.show(ui, shared),
                Tab::Lyrics => self.lyrics.show(ui, shared),
                Tab::Backup => self.backup.show(ui, shared),
                Tab::Plugins => self.plugins.show(ui, shared),
            });
        });
    }
}
