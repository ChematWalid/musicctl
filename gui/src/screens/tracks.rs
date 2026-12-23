//! The tracks of the library, of a playlist or of a search, and one track's details.

use cpui::{IconName, Response, Ui};

use super::list_order::{order_menu, order_problem};
use super::playlists::Playlists;
use crate::components::collection_header::CollectionHeader;
use crate::components::empty::empty;
use crate::components::filter_notice::{FilterNotice, filter_notice};
use crate::components::loaded::loaded;
use crate::components::playlist_menu::{Target, playlist_menu};
use crate::components::problem::problem;
use crate::components::search_bar::{SearchBar, SearchEvent, search_bar};
use crate::components::selection_bar::selection_bar;
use crate::components::track_actions::{TrackAction, TrackActions, list_buttons};
use crate::components::track_details::track_details;
use crate::components::track_table::{TrackTable, TrackTableEvents};
use crate::state::browse::Browse;
use crate::state::library::{Amount, Source};
use crate::state::player::Player;
use crate::state::queue::Place;
use crate::state::shared::Shared;
use crate::state::sorting::SortKey;
use crate::text::{count_tracks, long_time};
use crate::theme::{self, size, space};

#[derive(Default)]
pub struct Tracks {
    pub focus_search: bool,
    /// Gives the keyboard to the songs, once they are there.
    focus_table: bool,
    /// Whether rows were selected with Ctrl or Shift: then also one gets the bar for a selection.
    marking: bool,
    /// Whether the tracks' menu was open in the last pass.
    menu: bool,
    /// Whether the details are open.
    pub pane: bool,
    /// Somebody tried to drag a song that cannot be moved now: the window says why.
    pub drag_refused: bool,
}

impl Tracks {
    /// `pane` is whether the details are open.
    pub fn new(pane: bool) -> Tracks {
        Tracks { pane, ..Tracks::default() }
    }

    pub fn show(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        browse: &mut Browse,
        playlists: &mut Playlists,
        player: &Player,
    ) {
        if browse.is_gone(shared) {
            browse.open(ui, shared, Source::Library);
        }
        self.search(ui, shared, browse);
        self.header(ui, shared, browse, playlists);
        self.table(ui, shared, browse, player);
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

    fn search(&mut self, ui: &mut Ui<'_>, shared: &Shared, browse: &mut Browse) {
        let bar = SearchBar {
            searched: matches!(browse.source, Source::Search(_)),
            filtered: !browse.applied_filter.is_empty() || browse.filter_error.is_some(),
            search: &mut browse.search,
            filter: &mut browse.filter,
            focus: std::mem::take(&mut self.focus_search),
        };
        match search_bar(ui, bar) {
            Some(SearchEvent::Search) => {
                let words = browse.search.trim();
                let source =
                    if words.is_empty() { Source::Library } else { Source::Search(words.to_owned()) };
                browse.open(ui, shared, source);
            }
            Some(SearchEvent::Filter) => browse.apply_filter(ui, shared),
            Some(SearchEvent::LeaveFilter) => {
                browse.clear_filter(ui, shared);
                self.focus_table = true;
            }
            None => {}
        }
        if let Some(error) = &browse.filter_error {
            problem(ui, error);
        }
    }

    fn header(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        browse: &mut Browse,
        playlists: &mut Playlists,
    ) {
        let title = match &browse.source {
            Source::Library => "Library".to_owned(),
            Source::Playlist(name) => name.clone(),
            Source::Search(words) => format!("Results for “{words}”"),
        };
        let shown = browse.shown();
        let about = if browse.tracks.value.is_none() {
            if browse.tracks.loading { "Loading…".to_owned() } else { String::new() }
        } else {
            how_much(browse.whole)
        };
        // The same for every window, as the covers are kept by size.
        let art = match browse.tracks.value {
            Some(_) => {
                let files = shown.iter().map(|track| track.file.as_str());
                shared.covers.several(ui, files, 4, size::COVER_HEADER / 2.0)
            }
            None => None,
        };
        // One cover alone fills the whole square.
        let art = match art {
            Some(art) if art.len() < 4 => {
                let files = shown.iter().map(|track| track.file.as_str());
                shared.covers.several(ui, files, 1, size::COVER_HEADER)
            }
            art => art,
        };
        let low = ui.window_size().1 < size::ROOMY_FROM;
        let header = CollectionHeader { title: &title, about: &about, art: art.as_deref(), low };
        header.show(ui, |ui| {
            ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
                toolbar(ui, shared, browse, playlists);
                let name = if self.pane { "Hide details" } else { "Show details" };
                let button = ui.button(name).icon(IconName::Info).icon_only().ghost();
                if button.tooltip(format_args!("{name} (I)")).clicked() {
                    self.toggle_details(ui, shared, browse);
                }
            });
        });
    }

    fn table(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, browse: &mut Browse, player: &Player) {
        if !browse.applied_filter.is_empty() && browse.tracks.value.is_some() {
            let shown = browse.shown().len();
            if let Some(FilterNotice::Clear) =
                filter_notice(ui, shown, browse.whole.songs, &browse.applied_filter)
            {
                browse.clear_filter(ui, shared);
                self.focus_table = true;
            }
            if shown == 0 {
                return;
            }
        }
        if browse.shown().is_empty() {
            nothing(ui, browse);
            return;
        }
        let beside = if self.pane { details_width(ui) } else { 0.0 };
        let width = ui.window_size().0 - beside;
        if width >= size::ALBUM_FROM || browse.order().key.needs_plays() {
            browse.read_plays(ui, shared);
        }
        let events = self.list(ui, shared, browse, player, width);
        if std::mem::take(&mut self.focus_table) {
            ui.focus(&events.response);
        }
        order_problem(ui, browse);
        self.on_events(ui, shared, browse, &events);
        if let Some(action) = self.selection_actions(ui, shared, browse, &events.response) {
            act(ui, shared, browse, action);
        }
    }

    /// The songs, in a window that leaves them `width`.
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
            lyrics: matches!(browse.source, Source::Search(_)),
            sortable: browse.sortable().is_some() && !shared.editing,
            menu_open: self.menu,
            order: Some(browse.order()),
            width,
        };
        // Each source has its own scroll position and focus.
        let key = format!("{:?}", browse.source);
        ui.key(key, |ui| {
            let covers = &mut shared.covers;
            table.show(ui, &mut browse.selection, &mut browse.cursor, player.current(), |ui, file| {
                covers.track(ui, file, size::COVER_ROW)
            })
        })
    }

    fn on_events(
        &mut self,
        ui: &Ui<'_>,
        shared: &mut Shared,
        browse: &mut Browse,
        events: &TrackTableEvents,
    ) {
        if let Some(row) = events.activated {
            browse.play_from(ui, shared, row);
        }
        if events.selected {
            let input = ui.input();
            self.marking = input.command || input.shift;
            self.inspect(ui, shared, browse);
        }
        if let Some((positions, gap)) = &events.moved {
            browse.move_to_gap(ui, shared, positions, *gap);
        }
        self.drag_refused |= events.refused;
        if let Some(key) = events.sorted {
            browse.set_order(browse.order().clicked(key));
        }
    }

    /// The menu of the songs and the bar for a selection.
    fn selection_actions(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &Shared,
        browse: &Browse,
        table: &Response,
    ) -> Option<TrackAction> {
        let (mut action, mut open) = (None, false);
        let actions = actions(browse, shared);
        ui.context_menu(table).children(|ui| {
            open = true;
            action = actions.menu(ui);
        });
        self.menu = open;
        let selected = browse.selection.len();
        if selected > 1 || (selected == 1 && self.marking) {
            action = selection_bar(ui, &actions).or(action);
        }
        action
    }

    /// The details of the track selected last, beside the page.
    pub fn details_pane(&self, ui: &mut Ui<'_>, shared: &mut Shared, browse: &Browse) {
        if !self.pane {
            return;
        }
        let width = details_width(ui);
        let shelf = theme::shelf(&ui.theme());
        ui.column().w(width).h_fill().bg(shelf).children(|ui| {
            let details = &browse.details;
            if details.value.is_none() && details.error.is_none() {
                if browse.inspected.is_empty() {
                    ui.empty("Select a song").description("Its tags and lyrics appear here.");
                } else {
                    ui.empty("Loading…");
                }
                return;
            }
            ui.key(&browse.inspected, |ui| {
                let pane = ui.scroll().fill().p(space::LARGE).gap(space::MEDIUM);
                pane.children(|ui| match &details.value {
                    Some(track) => {
                        let side = width - 2.0 * space::LARGE;
                        let art = shared.covers.track(ui, &track.file, side);
                        track_details(ui, track, &art, side);
                    }
                    None => loaded(ui, details, |_, _| {}),
                });
            });
        });
    }
}

fn details_width(ui: &Ui<'_>) -> f32 {
    if ui.window_size().0 < size::DETAILS_FROM { size::DETAILS_NARROW } else { size::DETAILS }
}

/// The number of songs and their length.
fn how_much(amount: Amount) -> String {
    let count = count_tracks(amount.songs);
    match amount.seconds {
        0 => count,
        seconds => format!("{count}, {}", long_time(seconds)),
    }
}

/// The buttons above the tracks.
fn toolbar(ui: &mut Ui<'_>, shared: &mut Shared, browse: &mut Browse, playlists: &mut Playlists) {
    let mut action = None;
    // Wraps where the window is narrow.
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        action = list_buttons(ui, browse.shown().is_empty());
        if let Source::Playlist(name) = &browse.source
            && let Some(event) = playlist_menu(ui, shared.editing, browse.order().key != SortKey::Own)
        {
            playlists.on_playlist(ui, shared, name, event);
        }
        order_menu(ui, browse);
    });
    if let Some(action) = actions(browse, shared).keys(ui).or(action) {
        act(ui, shared, browse, action);
    }
}

fn actions<'a>(browse: &Browse, shared: &'a Shared) -> TrackActions<'a> {
    TrackActions {
        shown: browse.shown().len(),
        selected: browse.selection.len(),
        pinned: browse.selected().iter().any(|t| t.pinned),
        in_playlist: matches!(browse.source, Source::Playlist(_)),
        sortable: browse.sortable().is_some(),
        gaps: browse.gaps(),
        editing: shared.editing,
        playlists: shared.known_playlists(),
    }
}

fn act(ui: &mut Ui<'_>, shared: &mut Shared, browse: &mut Browse, action: TrackAction) {
    match action {
        TrackAction::PlayAll => browse.play_all(ui, shared),
        TrackAction::Play => browse.play_selected(ui, shared),
        TrackAction::PlayOnly => browse.play_only(ui, shared),
        TrackAction::PlayNext => browse.enqueue(ui, shared, Place::Next),
        TrackAction::Queue => browse.enqueue(ui, shared, Place::End),
        TrackAction::Shuffle => browse.shuffle(ui, shared),
        TrackAction::Add(Target::Existing(name)) => browse.add(ui, shared, &name),
        TrackAction::Add(Target::New) => browse.add_to_new(ui, shared),
        TrackAction::Remove => browse.remove(ui, shared),
        TrackAction::Move(gap) => browse.move_selected(ui, shared, gap),
        TrackAction::MoveTo => browse.move_to_typed(ui, shared),
        TrackAction::Unpin => browse.unpin(ui, shared),
        TrackAction::Deselect => browse.selection.clear(),
    }
}

/// Why there are no tracks.
fn nothing(ui: &mut Ui<'_>, browse: &Browse) {
    if browse.tracks.error.is_some() {
        loaded(ui, &browse.tracks, |_, _| {});
    } else if browse.tracks.loading || browse.tracks.is_new() {
        ui.empty("Loading…").children(|ui| {
            ui.spinner();
        });
    } else if matches!(browse.source, Source::Playlist(_)) {
        let about = "Select songs in the library, then “Add to…”.";
        empty(ui, IconName::Music, "This playlist is empty", about);
    } else {
        empty(ui, IconName::Music, "No songs", "");
    }
}
