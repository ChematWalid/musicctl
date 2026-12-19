//! Exchange with online services and other players. One module per tab.

mod download;
mod exchange;
mod players;
mod scrobble;

use cpui::Ui;

use self::download::Download;
use self::exchange::Exchange;
use self::players::Players;
use crate::components::header::header;
use crate::state::shared::Shared;
use crate::theme::space;

#[derive(Default)]
pub struct Services {
    tab: Tab,
    download: Download,
    exchange: Exchange,
    players: Players,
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
    /// Something ran that may have changed which players are on.
    pub fn reload(&mut self) {
        self.players.sinks.reload();
    }

    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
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
                Tab::Exchange => self.exchange.show(ui, shared),
                Tab::Players => self.players.show(ui, shared),
                Tab::Scrobble => scrobble::show(ui, shared),
            });
        });
    }
}
