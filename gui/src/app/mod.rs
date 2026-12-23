//! The window: its state, and what happens in each frame.

mod commands;
mod events;
mod layout;
mod page;
mod remember;
#[cfg(test)]
mod tests;
mod tint;

use std::sync::Arc;
use std::sync::mpsc::Receiver;

use cpui::{App, Bitmap, Options, Ui, Window as WindowId};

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
use crate::state::queue::Queue;
use crate::state::shared::{Shared, Task};
use crate::state::sorting::Order;
use crate::state::window::{Window, WindowState};
use crate::theme::{self, Tint, size};

/// How the window opens: as `state` says it was.
pub fn options(state: &WindowState) -> Options {
    // `assets/musicctl-gui.svg` at 128 px. On Wayland the icon comes from the menu entry instead.
    let icon = Bitmap::from_png(include_bytes!("../../assets/icon.png")).expect("icon.png is a valid PNG");
    Options::new("musicctl")
        .app_id("musicctl-gui")
        .icon(icon)
        .size(state.size.0, state.size.1)
        .maximized(state.maximised)
        .min_size(size::WINDOW_MIN.0, size::WINDOW_MIN.1)
        .themes(theme::light(Tint::default()), theme::dark(Tint::default()))
        .fonts(theme::fonts())
}

pub struct Gui {
    // What all screens use.
    pub shared: Shared,
    inbox: Receiver<Task>,
    started: bool,
    /// What is kept until the next start.
    pub window: Window,
    /// The window was asked to close, and the user is to be asked about the music.
    closing: bool,
    /// Whether the answer to that is for every time.
    always: bool,
    /// Whether the window is known to fit on its screen.
    fits: bool,
    tint: tint::Fade,
    pub page: Page,
    /// Why the last action failed.
    error: Notice,
    pub player: Player,
    /// What plays next.
    pub queue: Queue,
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
    /// Shows what `window` remembers.
    pub fn new(client: Arc<dyn Client>, window: Window) -> Gui {
        let (shared, inbox) = Shared::new(client);
        let state = &window.state;
        Gui {
            page: state.page,
            browse: Browse::new(state.source.clone(), state.orders.clone()),
            tracks: Tracks::new(state.details),
            shared,
            inbox,
            started: false,
            tint: tint::Fade::default(),
            error: Notice::new("error"),
            player: Player::default(),
            queue: Queue::default(),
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
            window,
            closing: false,
            always: false,
            fits: false,
        }
    }

    /// Shows the songs of `source`.
    pub fn open(&mut self, ui: &Ui<'_>, source: Source) {
        self.page = Page::Tracks;
        self.browse.open(ui, &self.shared, source);
    }
}

impl App for Gui {
    fn ui(&mut self, ui: &mut Ui<'_>) {
        if !self.started {
            self.started = true;
            ui.set_keymap(keymap()); // here and not in the options, so that tests have the keys too
            self.shared.listen(ui);
        }
        while let Ok(task) = self.inbox.try_recv() {
            task(self, ui);
        }
        self.refresh(ui);
        if ui.action(Command::Undo) {
            self.shared.undo(ui, &mut self.queue);
        }
        if ui.action(Command::Details) && self.page == Page::Tracks {
            self.tracks.toggle_details(ui, &self.shared, &mut self.browse);
        }
        if ui.action(Command::OwnOrder) && matches!(self.browse.source, Source::Playlist(_)) {
            self.browse.set_order(Order::default());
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
        self.remember(ui);
    }

    fn close_requested(&mut self, _: WindowId) -> bool {
        self.may_close()
    }
}
