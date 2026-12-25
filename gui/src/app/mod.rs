//! The window: its state, and what happens in each frame.

mod dialogs;
mod dragging;
mod errors;
mod keys;
mod layout;
mod look;
mod navigation;
mod remedies;
mod remember;
#[cfg(test)]
pub mod tests;
mod tint;
mod title_bar;
mod updates;

use std::ops::{Deref, DerefMut};
use std::sync::Arc;
use std::sync::mpsc::Receiver;

use cpui::{App, Bitmap, Locale, Options, Ui, Window as WindowId};

use crate::look::Look;
use crate::nav::{Page, keymap};
use crate::platform::settings::{counts_to_twelve, wants_no_motion};
use crate::platform::title_bar::draws_own_bar;
use crate::screens::activity::Activity;
use crate::screens::collections::Lists;
use crate::screens::discover::Discover;
use crate::screens::home::Home;
use crate::screens::playing::Playing;
use crate::screens::query::Query;
use crate::screens::services::Services;
use crate::screens::settings::Settings;
use crate::screens::smart::Smart;
use crate::screens::stats::Stats;
use crate::screens::stats::year::YearPage;
use crate::screens::tracks::Tracks;
use crate::screens::upkeep::Upkeep;
use crate::state::client::Client;
use crate::state::message::forget_messages;
use crate::state::model::Model;
use crate::state::notice::Notice;
use crate::state::shared::Task;
use crate::state::window::{Window, WindowState};
use crate::theme::{self, Tint, size};

/// The GUI with what `window` remembers, and how it opens.
pub fn opened(client: Arc<dyn Client>, window: Window) -> (Options, Gui) {
    let (still, own_bar) = (wants_no_motion(), draws_own_bar());
    let options = options(&window.state, still).decorations(!own_bar);
    let mut gui = Gui { still, ..Gui::new(client, window) };
    gui.shared.own_bar = own_bar;
    (options, gui)
}

/// How the window opens: as `state` says it was. On a desktop that is `still`, nothing moves.
///
/// The icon is `assets/musicctl-gui.svg` at 128 px. On Wayland it comes from the menu entry instead.
fn options(state: &WindowState, still: bool) -> Options {
    let icon = Bitmap::from_png(include_bytes!("../../assets/icon.png")).expect("icon.png is a valid PNG");
    let themes = theme::themes(&state.look, Tint::default(), still);
    Options::new("musicctl")
        .app_id("musicctl-gui")
        .icon(icon)
        .size(state.size.0, state.size.1)
        .maximized(state.maximised)
        .min_size(size::WINDOW_MIN.0, size::WINDOW_MIN.1)
        .themes(themes[0], themes[1])
        .appearance(state.look.brightness.appearance())
        .fonts(theme::fonts())
}

/// English, as the window is, with the clock of the user's system.
fn locale() -> Locale {
    let mut locale = Locale::en();
    locale.twelve_hour_clock = counts_to_twelve();
    locale.no_results = "Nothing here has this name";
    locale
}

pub struct Gui {
    pub model: Model,
    inbox: Receiver<Task>,
    started: bool,
    /// The window was asked to close, and the user is to be asked about the music.
    closing: bool,
    /// The user agreed to lose what the closing window ends.
    agreed: bool,
    /// Whether the answer to that is for every time.
    always: bool,
    /// Whether the window is known to fit on its screen.
    fits: bool,
    tint: tint::Fade,
    /// What the toolkit was given last.
    worn: (Look, Tint),
    /// The desktop asks for no motion.
    still: bool,
    keys: keys::Keys,
    hold: dragging::Hold,
    /// Why the last action failed.
    error: Notice,
    /// What it says.
    error_text: String,
    pub home: Home,
    pub tracks: Tracks,
    pub playing: Playing,
    pub lists: Lists,
    pub query: Query,
    pub discover: Discover,
    pub services: Services,
    pub smart: Smart,
    pub stats: Stats,
    pub year_page: YearPage,
    pub upkeep: Upkeep,
    pub settings: Settings,
    pub activity: Activity,
}

impl Gui {
    /// Shows what `window` remembers.
    pub fn new(client: Arc<dyn Client>, window: Window) -> Gui {
        let details = window.state.details;
        let worn = (window.state.look.clone(), Tint::default());
        let (model, inbox) = Model::new(client, window);
        Gui {
            home: Home::default(),
            tracks: Tracks::new(details),
            model,
            inbox,
            started: false,
            tint: tint::Fade::default(),
            worn,
            still: false,
            keys: keys::Keys::default(),
            hold: dragging::Hold::default(),
            error: Notice::new("error"),
            error_text: String::new(),
            playing: Playing::default(),
            lists: Lists::default(),
            query: Query::default(),
            discover: Discover::default(),
            services: Services::default(),
            smart: Smart,
            stats: Stats::default(),
            year_page: YearPage::default(),
            upkeep: Upkeep::default(),
            settings: Settings::default(),
            activity: Activity::default(),
            closing: false,
            agreed: false,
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

impl App for Gui {
    /// The keys and words are set here and not in the options, so that tests have them too.
    fn ui(&mut self, ui: &mut Ui<'_>) {
        if !self.started {
            self.started = true;
            let own = self.shared.look.word("motion") == "none";
            self.still |= ui.theme().motion == 0.0 && !own;
            forget_messages();
            ui.set_keymap(keymap());
            ui.set_locale(locale());
            self.shared.listen(ui);
            self.model.tell_news(ui);
        }
        while let Ok(task) = self.inbox.try_recv() {
            task(&mut self.model, ui);
        }
        self.shared.questions.in_front = dialogs::is_any_open(ui);
        self.shared.refusals.in_sight = false;
        self.follow_names();
        self.refresh(ui);
        let Model { shared, daily, home, suggestions, page, .. } = &mut self.model;
        daily.follow(ui, shared);
        home.follow(ui, shared, suggestions, *page == Page::Home);
        self.begin_dragging(ui);
        self.keys(ui);
        self.look_keys(ui);
        self.model.follow_themes(ui);
        self.take_colour(ui);
        self.layout(ui);
        self.model.save_numbers(ui);
        self.take_files(ui);
        self.end_dragging(ui);
        self.follow_trail();
        self.shared.load_covers(ui);
        self.remember(ui);
    }

    fn close_requested(&mut self, _: WindowId) -> bool {
        self.may_close()
    }
}
