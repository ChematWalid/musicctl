//! All that the window knows: what was read from musicctl, and what a finished call may change. The
//! screens keep only what is typed and chosen there.

use std::collections::BTreeSet;
use std::sync::Arc;
use std::sync::mpsc::Receiver;
use std::time::Instant;

use cpui::Ui;
use serde_json::Value;

use super::asked::Wish;
use super::browse::Browse;
use super::client::Client;
use super::collections::Collections;
use super::config::Settings;
use super::counting::Counting;
use super::daily::Daily;
use super::downloads::Lists;
use super::filter::Filter;
use super::home::Home;
use super::library::{Details, Source};
use super::loaded::Loaded;
use super::overview::Overview;
use super::phone::Phone;
use super::player::Player;
use super::playlist_actions::Forms;
use super::query::Query;
use super::queue::Queue;
use super::search::Search;
use super::setup::Setup;
use super::shared::{Shared, Task};
use super::sinks::Sink;
use super::smart::Smart;
use super::statistics::Statistics;
use super::suggestions::Suggestions;
use super::themes::Themes;
use super::trail::Trail;
use super::updates::Updates;
use super::upkeep::Upkeep;
use super::versions::Versions;
use super::window::Window;
use super::year::Year;
use crate::nav::Page;

pub struct Model {
    pub shared: Shared,
    /// What is kept until the next start.
    pub window: Window,
    /// The player that the last window left playing, until this one hears of a player.
    pub left_playing: Option<String>,
    pub page: Page,
    /// What to put on now.
    pub home: Home,
    pub player: Player,
    /// What plays next.
    pub queue: Queue,
    pub browse: Browse,
    pub search: Search,
    /// The page of all playlists.
    pub overview: Overview,
    /// All artists and albums.
    pub collections: Collections,
    /// Where the user was.
    pub trail: Trail,
    /// The lyrics of the song that plays, with the rest that is known of it.
    pub words: Loaded<Details>,
    pub query: Query,
    pub suggestions: Suggestions,
    /// The recommendation playlists of each day.
    pub daily: Daily,
    /// The service that counts what is played.
    pub counting: Counting,
    pub phone: Phone,
    /// How a playlist was before.
    pub versions: Loaded<Versions>,
    /// Between a playlist here and on a service.
    pub difference: Loaded<Value>,
    pub sinks: Loaded<Vec<Sink>>,
    pub smart: Smart,
    pub stats: Statistics,
    pub year: Year,
    pub setup: Setup,
    pub upkeep: Upkeep,
    /// Newer versions of musicctl.
    pub updates: Updates,
    pub settings: Settings,
    pub themes: Themes,
    /// The dialogs about playlists.
    pub forms: Forms,
    /// When the disk of the library was looked for last while it is not there.
    pub missing_disk: Option<Instant>,
    /// New music to look for, until the page for it takes it.
    pub wish: Option<Wish>,
}

/// Where the window opens after `last`. The guide goes on where it was left; Home opens it if it is needed.
fn first_page(last: Page, guide: usize) -> Page {
    if last == Page::Setup && guide == 0 { Page::Home } else { last }
}

impl Model {
    /// Shows what `window` remembers. The tasks are what finished calls do, in the window's thread.
    pub fn new(client: Arc<dyn Client>, window: Window) -> (Model, Receiver<Task>) {
        let (mut shared, inbox) = Shared::new(client, Lists::new(window.folder().join("lists")));
        shared.look = window.state.look.clone();
        let state = &window.state;
        let (without_guide, step) = (state.without_guide, state.guide);
        let model = Model {
            page: first_page(state.page, state.guide),
            search: Search::new(&state.source),
            browse: Browse::new(state.source.clone(), state.orders.clone()),
            overview: Overview { look: state.playlists, ..Overview::default() },
            shared,
            left_playing: state.left_playing.clone(),
            window,
            home: Home::default(),
            player: Player::default(),
            queue: Queue::default(),
            collections: Collections::default(),
            trail: Trail::default(),
            words: Loaded::default(),
            query: Query::default(),
            suggestions: Suggestions::default(),
            daily: Daily::default(),
            counting: Counting::default(),
            phone: Phone::default(),
            versions: Loaded::default(),
            difference: Loaded::default(),
            sinks: Loaded::default(),
            smart: Smart::default(),
            stats: Statistics::default(),
            year: Year::default(),
            setup: Setup { without_guide, step, ..Setup::default() },
            upkeep: Upkeep::default(),
            updates: Updates::default(),
            settings: Settings::default(),
            themes: Themes::default(),
            forms: Forms::default(),
            missing_disk: None,
            wish: None,
        };
        (model, inbox)
    }

    /// Shows the songs of `source`.
    pub fn open(&mut self, ui: &Ui<'_>, source: Source) {
        self.page = Page::Tracks;
        self.search.follow(&source);
        self.browse.open(ui, &self.shared, source);
    }

    /// Shows the songs, the artists or the albums of the library.
    pub fn show_library(&mut self, ui: &Ui<'_>, page: Page) {
        if page == Page::Tracks {
            self.open(ui, Source::Library);
        }
        self.page = page;
    }

    /// Shows the songs of the library that pass `filter`.
    pub fn open_filtered(&mut self, ui: &Ui<'_>, filter: String) {
        self.page = Page::Tracks;
        self.search.follow(&Source::Library);
        let filter = Filter::written(filter);
        self.browse.open_as(ui, &self.shared, Source::Library, filter, BTreeSet::new());
    }
}
