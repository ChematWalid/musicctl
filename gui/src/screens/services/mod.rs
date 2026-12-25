//! Exchange with online services and other players. One module per tab.

mod download;
mod exchange;
mod players;
mod scrobble;

use cpui::Ui;
use serde_json::Value;

use self::download::Download;
use self::exchange::Exchange;
use crate::components::header::header;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::state::sinks::Sink;
use crate::theme::space;

#[derive(Default)]
pub struct Services {
    tab: Tab,
    download: Download,
    exchange: Exchange,
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Tab {
    #[default]
    Download,
    Exchange,
    Players,
    Scrobble,
}

impl Services {
    /// A playlist that may be chosen here is called `new` now.
    pub fn rename(&mut self, old: &str, new: &str) {
        self.exchange.rename(old, new);
    }

    /// Whether there are links that were not downloaded.
    pub fn has_links(&self) -> bool {
        self.download.has_links()
    }

    pub fn show(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        difference: &mut Loaded<Value>,
        sinks: &mut Loaded<Vec<Sink>>,
    ) {
        header(ui, "Sync and services", "Keep your library, streaming services and players the same.");
        let tabs = [
            (Tab::Download, "Download"),
            (Tab::Exchange, "Push and pull"),
            (Tab::Players, "Players"),
            (Tab::Scrobble, "Listening history"),
        ];
        ui.tabs(&mut self.tab, &tabs).line();
        ui.key(self.tab as u8, |ui| {
            ui.scroll().fill().gap(space::MEDIUM).children(|ui| match self.tab {
                Tab::Download => self.download.show(ui, shared),
                Tab::Exchange => self.exchange.show(ui, shared, difference),
                Tab::Players => players::show(ui, shared, sinks),
                Tab::Scrobble => scrobble::show(ui, shared),
            });
        });
    }
}
