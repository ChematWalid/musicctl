//! The window: its state, and what happens in each frame.

mod commands;
mod events;
mod layout;
mod page;
#[cfg(test)]
mod tests;
mod tint;

use std::sync::Arc;
use std::sync::mpsc::Receiver;

use cpui::{App, Bitmap, Options, Ui};

pub use self::commands::{Command, keymap};
pub use self::page::{MUSIC, Page, TOOLS};
use crate::screens::activity::Activity;
use crate::screens::discover::Discover;
use crate::screens::playing::Playing;
use crate::screens::playlists::Playlists;
use crate::screens::query::Query;
use crate::screens::services::Services;
use crate::screens::settings::Settings;
use crate::screens::smart::Smart;
use crate::screens::stats::Stats;
use crate::screens::tracks::Tracks;
use crate::screens::upkeep::Upkeep;
use crate::state::browse::Browse;
use crate::state::client::Client;
use crate::state::library::Source;
use crate::state::notice::Notice;
use crate::state::player::Player;
use crate::state::shared::{Shared, Task};
use crate::theme::{self, Tint, size};

pub fn options() -> Options {
    // `assets/musicctl-gui.svg` at 128 px. On Wayland the icon comes from the menu entry instead.
    let icon = Bitmap::from_png(include_bytes!("../../assets/icon.png")).expect("icon.png is a valid PNG");
    Options::new("musicctl")
        .app_id("musicctl-gui")
        .icon(icon)
        .size(size::WINDOW.0, size::WINDOW.1)
        .min_size(size::WINDOW_MIN.0, size::WINDOW_MIN.1)
        .themes(theme::light(Tint::default()), theme::dark(Tint::default()))
        .fonts(theme::fonts())
        .keymap(keymap())
}

pub struct Gui {
    // What all screens use.
    pub shared: Shared,
    inbox: Receiver<Task>,
    started: bool,
    tint: tint::Fade,
    pub page: Page,
    /// Why the last action failed.
    error: Notice,
    pub player: Player,
    pub browse: Browse,
    // Screens.
    pub tracks: Tracks,
    pub playlists: Playlists,
    pub playing: Playing,
    pub query: Query,
    pub discover: Discover,
    pub services: Services,
    pub smart: Smart,
    pub stats: Stats,
    pub upkeep: Upkeep,
    pub settings: Settings,
    pub activity: Activity,
}

impl Gui {
    pub fn new(client: Arc<dyn Client>) -> Gui {
        let (shared, inbox) = Shared::new(client);
        Gui {
            shared,
            inbox,
            started: false,
            tint: tint::Fade::default(),
            page: Page::Tracks,
            error: Notice::new("error"),
            player: Player::default(),
            browse: Browse::default(),
            tracks: Tracks::default(),
            playlists: Playlists::default(),
            playing: Playing::default(),
            query: Query::default(),
            discover: Discover::default(),
            services: Services::default(),
            smart: Smart::default(),
            stats: Stats::default(),
            upkeep: Upkeep::default(),
            settings: Settings::default(),
            activity: Activity::default(),
        }
    }

    /// Shows the tracks of `source` that pass the typed filter.
    pub fn open(&mut self, ui: &Ui<'_>, source: Source) {
        self.page = Page::Tracks;
        self.browse.open(ui, &self.shared, source);
    }
}

impl App for Gui {
    fn ui(&mut self, ui: &mut Ui<'_>) {
        if !self.started {
            self.started = true;
            self.shared.listen(ui);
        }
        while let Ok(task) = self.inbox.try_recv() {
            task(self, ui);
        }
        self.refresh(ui);
        if ui.action(Command::Undo) {
            self.shared.undo(ui);
        }
        if ui.action(Command::Activity) {
            self.page = Page::Activity;
        }
        if ui.action(Command::Accounts) {
            self.page = Page::Settings;
            self.settings.show_accounts();
        }
        if ui.action(Command::Search) {
            self.page = Page::Tracks;
            self.tracks.focus_search = true;
        }
        self.take_colour(ui);
        self.layout(ui);
        self.shared.load_covers(ui);
    }
}
