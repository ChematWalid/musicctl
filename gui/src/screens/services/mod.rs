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
use crate::state::tabs::ServicesTab as Tab;
use crate::theme::space;

#[derive(Default)]
pub struct Services {
    download: Download,
    exchange: Exchange,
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
        header(
            ui,
            shared.here.back.as_deref(),
            "Sync and services",
            "Keep your library, streaming services and players the same.",
        );
        let tabs = [
            (Tab::Download, "Download"),
            (Tab::Exchange, "Push and pull"),
            (Tab::Players, "Players"),
            (Tab::Scrobble, "Listening history"),
        ];
        ui.tabs(&mut shared.here.tabs.services, &tabs).line();
        ui.key(shared.here.tabs.services as u8, |ui| {
            let area = ui.scroll().fill().gap(space::MEDIUM);
            let ((), area) = area.children_with_response(|ui| match shared.here.tabs.services {
                Tab::Download => self.download.show(ui, shared),
                Tab::Exchange => self.exchange.show(ui, shared, difference),
                Tab::Players => players::show(ui, shared, sinks),
                Tab::Scrobble => scrobble::show(ui, shared),
            });
            shared.here.scrolled.keep(ui, &area);
        });
    }
}
