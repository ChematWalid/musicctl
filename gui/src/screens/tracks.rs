//! The tracks of the library, of a playlist or of a search, and one track's details.

use cpui::{IconName, Ui};

use super::playlists::Playlists;
use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::components::playlist_menu::{Target, playlist_menu};
use crate::components::search_bar::{SearchBar, SearchEvent, search_bar};
use crate::components::track_actions::{TrackAction, TrackActions};
use crate::components::track_details::track_details;
use crate::components::track_table::TrackTable;
use crate::state::browse::Browse;
use crate::state::library::Source;
use crate::state::shared::Shared;
use crate::text::count_tracks;
use crate::theme::{size, space};

#[derive(Default)]
pub struct Tracks {
    pub focus_search: bool,
    /// Whether the tracks' menu was open in the last pass.
    menu: bool,
    /// Whether the details are open, if the user chose.
    pane: Option<bool>,
}

impl Tracks {
    pub fn show(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        browse: &mut Browse,
        playlists: &mut Playlists,
    ) {
        if browse.is_gone(shared) {
            browse.open(ui, shared, Source::Library);
        }
        self.search(ui, shared, browse);
        self.title(ui, browse);
        toolbar(ui, shared, browse, playlists);
        self.table(ui, shared, browse);
    }

    fn search(&mut self, ui: &mut Ui<'_>, shared: &Shared, browse: &mut Browse) {
        let bar = SearchBar {
            searched: matches!(browse.source, Source::Search(_)),
            filtered: !browse.applied_filter.is_empty(),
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
            Some(SearchEvent::Filter) => browse.open(ui, shared, browse.source.clone()),
            None => {}
        }
    }

    fn title(&mut self, ui: &mut Ui<'_>, browse: &Browse) {
        ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
            let title = match &browse.source {
                Source::Library => "Library".to_owned(),
                Source::Playlist(name) => name.clone(),
                Source::Search(words) => format!("Results for “{words}”"),
            };
            ui.title(title).truncate();
            let count = browse.shown().len();
            let count = if browse.tracks.loading {
                "Loading…".to_owned()
            } else if browse.tracks.value.is_none() {
                String::new()
            } else if browse.selection.is_empty() {
                count_tracks(count)
            } else {
                format!("{} of {count} selected", browse.selection.len())
            };
            ui.text(count).muted();
            ui.spacer();
            let open = self.has_details(ui);
            let details = ui.button(if open { "Hide details" } else { "Show details" });
            if details.icon(IconName::Info).ghost().small().clicked() {
                self.pane = Some(!open);
            }
        });
    }

    fn table(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, browse: &mut Browse) {
        if browse.shown().is_empty() {
            nothing(ui, browse);
            return;
        }
        let table = TrackTable {
            tracks: browse.tracks.value.as_deref().unwrap_or_default(),
            numbered: matches!(browse.source, Source::Playlist(_)),
            lyrics: matches!(browse.source, Source::Search(_)),
            sortable: browse.sortable().is_some() && !shared.editing,
            menu_open: self.menu,
        };
        // Each source has its own scroll position and focus.
        let key = format!("{:?}", browse.source);
        let events = ui.key(key, |ui| table.show(ui, &mut browse.selection));
        if let Some(row) = events.activated {
            browse.play_from(ui, shared, row);
        }
        if events.selected
            && let [track] = browse.selected().as_slice()
        {
            let file = track.file.clone();
            browse.inspect(ui, shared, file);
        }
        if let Some((positions, gap)) = events.moved {
            browse.move_to_gap(ui, shared, &positions, gap);
        }
        let (mut action, mut open) = (None, false);
        let actions = actions(browse, shared);
        ui.context_menu(&events.response).children(|ui| {
            open = true;
            action = actions.menu(ui);
        });
        self.menu = open;
        if let Some(action) = action {
            act(ui, shared, browse, action);
        }
    }

    fn has_details(&self, ui: &Ui<'_>) -> bool {
        self.pane.unwrap_or(ui.window_size().0 >= size::DETAILS_FROM)
    }

    /// The details of the track selected last, beside the page.
    pub fn details_pane(&self, ui: &mut Ui<'_>, browse: &Browse) {
        if !self.has_details(ui) {
            return;
        }
        ui.vertical_separator();
        let narrow = ui.window_size().0 < size::DETAILS_FROM;
        let width = if narrow { size::DETAILS_NARROW } else { size::DETAILS };
        ui.column().w(width).h_fill().children(|ui| {
            let details = &browse.details;
            if details.value.is_none() && details.error.is_none() {
                if browse.inspected.is_empty() {
                    ui.empty("Select a track").description("Its tags and lyrics appear here.");
                } else {
                    ui.empty("Loading…");
                }
                return;
            }
            ui.key(&browse.inspected, |ui| {
                let pane = ui.scroll().fill().p(space::LARGE).gap(space::MEDIUM);
                pane.children(|ui| match &details.value {
                    Some(track) => track_details(ui, track),
                    None => loaded(ui, details, |_, _| {}),
                });
            });
        });
    }
}

/// The buttons above the tracks.
fn toolbar(ui: &mut Ui<'_>, shared: &mut Shared, browse: &mut Browse, playlists: &mut Playlists) {
    let mut action = None;
    // Wraps where the window is narrow.
    ui.flow().w_fill().gap(space::SMALL).children(|ui| {
        action = actions(browse, shared).buttons(ui);
        if let Source::Playlist(name) = &browse.source
            && let Some(event) = playlist_menu(ui, shared.editing)
        {
            playlists.on_playlist(ui, shared, name, event);
        }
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
        TrackAction::Play => browse.play_selected(ui, shared),
        TrackAction::Add(Target::Existing(name)) => browse.add(ui, shared, &name),
        TrackAction::Add(Target::New) => browse.add_to_new(ui, shared),
        TrackAction::Remove => browse.remove(ui, shared),
        TrackAction::Move(gap) => browse.move_selected(ui, shared, gap),
        TrackAction::MoveTo => browse.move_to_typed(ui, shared),
        TrackAction::Unpin => browse.unpin(ui, shared),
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
    } else if !browse.applied_filter.is_empty() {
        empty(ui, IconName::Music, "No tracks", "Nothing passes the filter.");
    } else if matches!(browse.source, Source::Playlist(_)) {
        let about = "Select tracks in the library, then “Add to…”.";
        empty(ui, IconName::Music, "This playlist is empty", about);
    } else {
        empty(ui, IconName::Music, "No tracks", "");
    }
}
