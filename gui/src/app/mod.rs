//! The window: its state, and what happens in each frame.

mod layout;
mod navigation;
mod remember;
#[cfg(test)]
mod tests;
mod tint;

use std::ops::{Deref, DerefMut};
use std::sync::Arc;
use std::sync::mpsc::Receiver;

use cpui::{App, Bitmap, Locale, Options, Theme, Ui, Window as WindowId};

use crate::nav::{Command, Page, keymap};
use crate::screens::activity::Activity;
use crate::screens::collections::Lists;
use crate::screens::discover::Discover;
use crate::screens::home::Home;
use crate::screens::playing::Playing;
use crate::screens::playlists::Playlists;
use crate::screens::query::Query;
use crate::screens::services::Services;
use crate::screens::settings::Settings;
use crate::screens::smart::Smart;
use crate::screens::stats::Stats;
use crate::screens::tracks::Tracks;
use crate::screens::upkeep::Upkeep;
use crate::state::client::Client;
use crate::state::library::Source;
use crate::state::model::Model;
use crate::state::notice::Notice;
use crate::state::shared::Task;
use crate::state::sorting::Order;
use crate::state::window::{Window, WindowState};
use crate::theme::{self, Tint, size};

/// How the window opens: as `state` says it was.
pub fn options(state: &WindowState) -> Options {
    // `assets/musicctl-gui.svg` at 128 px. On Wayland the icon comes from the menu entry instead.
    let icon = Bitmap::from_png(include_bytes!("../../assets/icon.png")).expect("icon.png is a valid PNG");
    let still = wants_no_motion();
    let themes = [theme::light(Tint::default()), theme::dark(Tint::default())];
    let themes = themes.map(|theme| if still { Theme { motion: 0.0, ..theme } } else { theme });
    Options::new("musicctl")
        .app_id("musicctl-gui")
        .icon(icon)
        .size(state.size.0, state.size.1)
        .maximized(state.maximised)
        .min_size(size::WINDOW_MIN.0, size::WINDOW_MIN.1)
        .themes(themes[0], themes[1])
        .fonts(theme::fonts())
        .locale(locale())
}

/// Whether the user turned animations off, where GNOME and most programs look for that: CPUI does not ask.
///
/// shortcut: read at the start only, and not from KDE's own settings. Leave it to CPUI once that knows.
fn wants_no_motion() -> bool {
    let ask = ["get", "org.gnome.desktop.interface", "enable-animations"];
    let said = std::process::Command::new("gsettings").args(ask).output();
    said.is_ok_and(|said| said.stdout.trim_ascii() == b"false")
}

/// English, as the window is, with the clock of the user's system.
fn locale() -> Locale {
    let mut locale = Locale::en();
    // Without glibc's `locale` nobody knows: then it counts to 24, as most of the world does.
    let format = std::process::Command::new("locale").arg("t_fmt").output();
    let format = format.map(|said| String::from_utf8_lossy(&said.stdout).into_owned()).unwrap_or_default();
    locale.twelve_hour_clock = counts_to_twelve(&format);
    locale
}

/// Whether a time in this format of `strftime` has a morning and an afternoon.
fn counts_to_twelve(format: &str) -> bool {
    ["%r", "%I", "%l", "%p", "%P"].iter().any(|part| format.contains(part))
}

pub struct Gui {
    pub model: Model,
    inbox: Receiver<Task>,
    started: bool,
    /// The window was asked to close, and the user is to be asked about the music.
    closing: bool,
    /// Whether the answer to that is for every time.
    always: bool,
    /// Whether the window is known to fit on its screen.
    fits: bool,
    tint: tint::Fade,
    /// Why the last action failed.
    error: Notice,
    // Screens.
    pub home: Home,
    pub tracks: Tracks,
    pub playlists: Playlists,
    pub playing: Playing,
    pub lists: Lists,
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
        let details = window.state.details;
        let (model, inbox) = Model::new(client, window);
        Gui {
            home: Home::default(),
            tracks: Tracks::new(details),
            model,
            inbox,
            started: false,
            tint: tint::Fade::default(),
            error: Notice::new("error"),
            playlists: Playlists::default(),
            playing: Playing::default(),
            lists: Lists::default(),
            query: Query::default(),
            discover: Discover::default(),
            services: Services::default(),
            smart: Smart::default(),
            stats: Stats::default(),
            upkeep: Upkeep::default(),
            settings: Settings::default(),
            activity: Activity::default(),
            closing: false,
            always: false,
            fits: false,
        }
    }
}

/// The window is what it knows and what is typed in it: both are asked for in the same way.
impl Deref for Gui {
    type Target = Model;

    fn deref(&self) -> &Model {
        &self.model
    }
}

impl DerefMut for Gui {
    fn deref_mut(&mut self) -> &mut Model {
        &mut self.model
    }
}

impl Gui {
    /// Does what the keys ask for, whatever page is shown.
    fn commands(&mut self, ui: &mut Ui<'_>) {
        // As pressed: what has the focus, such as an entry of the sidebar, may take the arrow for itself.
        let pressed = &ui.input().shortcuts;
        let pressed = keymap().keys(Command::Back).any(|key| pressed.contains(&key));
        if pressed || ui.action(Command::Back) || ui.back_pressed() {
            self.back(ui);
        }
        if ui.action(Command::Like) {
            self.like_playing(ui);
        }
        if ui.action(Command::Undo) {
            let Model { shared, queue, suggestions, .. } = &mut self.model;
            shared.undo(ui, queue, suggestions);
        }
        if ui.action(Command::Details) && self.page == Page::Tracks {
            self.tracks.toggle_details(ui, &self.model.shared, &mut self.model.browse);
        }
        if ui.action(Command::OwnOrder) && matches!(self.browse.source, Source::Playlist(_)) {
            self.browse.set_order(Order::default());
        }
        if ui.action(Command::NextPreview) {
            self.model.suggestions.preview_next(ui, &mut self.model.shared);
        }
        self.follow_commands(ui);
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
            task(&mut self.model, ui);
        }
        self.refresh(ui);
        let Model { shared, daily, home, suggestions, page, .. } = &mut self.model;
        daily.follow(ui, shared);
        home.follow(ui, shared, suggestions, *page == Page::Home);
        self.commands(ui);
        self.take_colour(ui);
        self.layout(ui);
        self.follow_trail();
        self.shared.load_covers(ui);
        self.remember(ui);
    }

    fn close_requested(&mut self, _: WindowId) -> bool {
        self.may_close()
    }
}
