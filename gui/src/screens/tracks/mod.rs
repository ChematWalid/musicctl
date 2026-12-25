//! The tracks of the library, of a playlist or of a search, and one track's details.

mod actions;
mod details;
mod header;
mod list_order;
mod search;

use cpui::{IconName, Ui};

use self::actions::{act, actions, use_songs};
use self::details::details_width;
pub use self::details::on_lyrics;
use self::list_order::order_problem;
use crate::components::artist_overview::artist_overview;
use crate::components::drop_target::is_over;
use crate::components::empty::empty_with;
use crate::components::empty_playlist::{Filling, empty_playlist};
use crate::components::filter_notice::{FilterNotice, filter_notice};
use crate::components::library_tabs::library_tabs;
use crate::components::loaded::loaded;
use crate::components::menus::known::Known;
use crate::components::menus::menu_on;
use crate::components::reading::waiting;
use crate::components::selection_bar::selection_bar;
use crate::components::track_actions::TrackAction;
use crate::components::track_table::{TrackTable, TrackTableEvents};
use crate::nav::{Command, Page};
use crate::screens::stats::on_stats;
use crate::state::asked::Wish;
use crate::state::browse::Browse;
use crate::state::daily::Daily;
use crate::state::library::Source;
use crate::state::player::Player;
use crate::state::search::Search;
use crate::state::shared::Shared;
use crate::theme::{size, space, spread};

#[derive(Default)]
pub struct Tracks {
    pub focus_search: bool,
    /// Gives the keyboard to the songs, once they are there.
    focus_table: bool,
    /// The same for the first of the results.
    focus_results: bool,
    /// Whether rows were selected with Ctrl or Shift: then also one gets the bar for a selection.
    marking: bool,
    /// Whether the tracks' menu was open in the last pass.
    menu: bool,
    /// Whether the details are open.
    pub pane: bool,
    /// The name of the place that Back leads to.
    pub back: Option<String>,
    /// Somebody tried to drag a song that cannot be moved now: the window says why.
    pub drag_refused: bool,
}

/// What this screen shows and changes, besides what it keeps itself.
pub struct Songs<'a> {
    pub browse: &'a mut Browse,
    pub search: &'a mut Search,
    pub player: &'a Player,
    pub daily: &'a Daily,
    /// Of the page and the details.
    pub width: f32,
}

impl Tracks {
    /// `pane` is whether the details are open.
    pub fn new(pane: bool) -> Tracks {
        Tracks { pane, ..Tracks::default() }
    }

    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, songs: &mut Songs<'_>) {
        if songs.browse.is_gone(shared) {
            songs.browse.open(ui, shared, Source::Library);
        }
        if songs.browse.source == Source::Library
            && let Some(page) = library_tabs(ui, Page::Tracks, self.back.as_deref(), |_| {})
        {
            shared.later(ui, move |model, ui| model.show_library(ui, page));
        }
        if self.search(ui, shared, songs) {
            return self.results(ui, shared, songs);
        }
        let Songs { browse, player, daily, width, .. } = songs;
        let width = *width;
        let playing = player.plays(&browse.source);
        self.header(ui, shared, browse, daily, playing);
        let beside = if self.pane { details_width(ui) } else { 0.0 };
        overview(ui, shared, browse, width - beside - 2.0 * space::PAGE);
        self.table(ui, shared, browse, player, width);
    }

    /// One step back to the whole list: the selection goes, then the filter, then the search.
    pub fn step_back(&mut self, ui: &Ui<'_>, shared: &Shared, browse: &mut Browse, search: &mut Search) {
        if !search.is_on(browse) && !browse.selection.is_empty() {
            browse.selection.clear();
        } else if !browse.applied_filter.is_empty() {
            browse.clear_filter(ui, shared);
        } else if !search.typed.is_empty() {
            search.typed.clear();
            self.leave_results(ui, shared, browse);
        }
    }

    pub fn select_all(&mut self, browse: &mut Browse) {
        browse.selection = (0..browse.shown().len()).collect();
        self.marking = true;
    }

    /// Opens or closes the details of the selected song. Nothing else does: the table would become
    /// narrower under the pointer.
    pub fn toggle_details(&mut self, ui: &Ui<'_>, shared: &Shared, browse: &mut Browse) {
        self.pane = !self.pane;
        self.inspect(ui, shared, browse);
    }

    /// Reads the details of the selected song, if they are open.
    fn inspect(&self, ui: &Ui<'_>, shared: &Shared, browse: &mut Browse) {
        if self.pane
            && let [track] = browse.selected().as_slice()
        {
            let file = track.file.clone();
            browse.inspect(ui, shared, file);
        }
    }

    fn table(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        browse: &mut Browse,
        player: &Player,
        width: f32,
    ) {
        if !browse.applied_filter.is_empty() && browse.tracks.value.is_some() {
            let shown = browse.shown().len();
            if let Some(FilterNotice::Clear) =
                filter_notice(ui, shown, browse.whole.songs, &browse.filter_on().in_words())
            {
                browse.clear_filter(ui, shared);
                self.focus_table = true;
            }
            if shown == 0 {
                return;
            }
        }
        if browse.shown().is_empty() {
            nothing(ui, shared, browse);
            return;
        }
        let beside = if self.pane { details_width(ui) } else { 0.0 };
        let width = (size::window(width) - beside) / spread(&ui.theme());
        if width >= size::ALBUM_FROM || browse.order().key.needs_plays() {
            browse.read_plays(ui, shared);
        }
        let events = self.list(ui, shared, browse, player, width);
        if std::mem::take(&mut self.focus_table) {
            ui.focus(&events.response);
        }
        shared.scrolled.keep(ui, &events.response);
        order_problem(ui, browse);
        self.on_events(ui, shared, browse, &events);
        if let Some(action) = self.selection_actions(ui, shared, browse, &events) {
            act(ui, shared, browse, action);
        }
    }

    /// The songs, in a window that leaves them `width`. Each source has its own scroll position and focus.
    fn list(
        &self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        browse: &mut Browse,
        player: &Player,
        width: f32,
    ) -> TrackTableEvents {
        let table = TrackTable {
            tracks: browse.tracks.value.as_deref().unwrap_or_default(),
            numbered: matches!(browse.source, Source::Playlist(_)),
            likes: Some(&shared.likes),
            lyrics: browse.source.words().is_some(),
            sortable: browse.sortable().is_some() && !shared.editing,
            menu_open: self.menu,
            order: Some(browse.order()),
            width,
        };
        let key = format!("{:?}", browse.source);
        ui.key(key, |ui| {
            let covers = &mut shared.covers;
            table.show(ui, &mut browse.selection, &mut browse.cursor, player.current(), |ui, file| {
                covers.track(ui, file, size::COVER_ROW)
            })
        })
    }

    /// Songs that are let go in the list itself stay where they are, unless it is in its own order.
    fn on_events(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        browse: &mut Browse,
        events: &TrackTableEvents,
    ) {
        use_songs(ui, shared, browse, events);
        if events.selected {
            let input = ui.input();
            self.marking = input.command || input.shift;
            self.inspect(ui, shared, browse);
        }
        if let Some((positions, gap)) = &events.moved {
            browse.move_to_gap(ui, shared, positions, *gap);
        }
        self.drag_refused |= ui.input().released
            && is_over(ui, shared.dragged.as_ref(), events.response.rect())
            && browse.sortable().is_none();
        if let Some(key) = events.sorted {
            browse.set_order(browse.order().clicked(key));
        }
    }

    /// The menu of the songs and the bar for a selection. The menu closes with what it was about.
    fn selection_actions(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &Shared,
        browse: &Browse,
        events: &TrackTableEvents,
    ) -> Option<TrackAction> {
        if browse.selection.is_empty() {
            self.menu = false;
            return None;
        }
        let actions = actions(browse, shared);
        let menu = menu_on(ui, events.spot(), || actions.menu());
        self.menu = menu.open;
        let mut action = menu.event;
        let selected = browse.selection.len();
        if selected > 1 || (selected == 1 && self.marking) {
            action = selection_bar(ui, &actions).or(action);
        }
        action
    }
}

/// The albums and favourites of an artist, above all songs, in this `width`.
fn overview(ui: &mut Ui<'_>, shared: &mut Shared, browse: &Browse, width: f32) {
    let Some(about) = &browse.about else { return };
    let Shared { covers, playlists, likes, lyrics, .. } = shared;
    let known = Known { playlists: playlists.value.as_deref().unwrap_or_default(), likes, lyrics };
    let art = |ui: &Ui<'_>, file: &str, side| covers.track(ui, file, side);
    if let Some(event) = artist_overview(ui, (about, known), width, art) {
        on_stats(ui, shared, event);
    }
}

/// Why there are no tracks.
fn nothing(ui: &mut Ui<'_>, shared: &mut Shared, browse: &Browse) {
    if browse.tracks.error.is_some() {
        loaded(ui, &browse.tracks, |_, _| {});
    } else if browse.tracks.loading || browse.tracks.is_new() {
        match shared.reading.now(ui) {
            Some(progress) => waiting(ui, Some(progress)),
            None => {
                ui.empty("Loading…").children(|ui| {
                    ui.spinner();
                });
            }
        }
    } else if let Source::Playlist(name) = &browse.source {
        fill(ui, shared, name);
    } else {
        empty_with(ui, IconName::Music, "No songs yet", "", |ui| {
            ui.row().w_fill().justify_center().children(|ui| {
                if ui.button("Add songs from a folder").icon(IconName::Folder).primary().clicked() {
                    ui.trigger(Command::Songs);
                }
            });
        });
    }
}

/// The ways to songs in the playlist `name`, which has none.
fn fill(ui: &mut Ui<'_>, shared: &mut Shared, name: &str) {
    let rule = shared.known_playlists().iter().find(|playlist| playlist.name == name);
    match empty_playlist(ui, rule.is_some_and(|playlist| playlist.rule.is_some())) {
        Some(Filling::Rule) => {
            let rule = rule.and_then(|playlist| playlist.rule.clone());
            shared.edit_rule(ui, rule.unwrap_or_default());
        }
        Some(Filling::Library) => shared.later(ui, |model, ui| model.open(ui, Source::Library)),
        Some(Filling::Song) => {
            let wish = Wish::SongFor(name.to_owned());
            shared.later(ui, |model, _| model.wish = Some(wish));
        }
        None => {}
    }
}
