//! The search above the songs, and what it finds while somebody types.

use cpui::accesskit::Role;
use cpui::{IconName, Response, Ui};

use super::actions::{act, actions};
use super::{Songs, Tracks};
use crate::components::empty::empty;
use crate::components::filter_menu::filter_menu;
use crate::components::nothing_found::{NextStep, nothing_found};
use crate::components::notice_line::notice_line;
use crate::components::problem::problem;
use crate::components::search_bar::{SearchBar, SearchEvent, search_bar};
use crate::components::search_results::{ResultsEvent, search_results};
use crate::components::track_table::TrackTable;
use crate::state::browse::Browse;
use crate::state::library::Source;
use crate::state::player::Player;
use crate::state::search::{Found, Kind};
use crate::state::shared::Shared;
use crate::theme::{size, space};

impl Tracks {
    /// The field, and the filter beside it. Returns whether the results take the place of the list.
    pub(super) fn search(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, songs: &mut Songs<'_>) -> bool {
        let Songs { browse, search, .. } = songs;
        let mut event = None;
        ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
            let playlist = browse.source.playlist().map(|name| (name, &mut search.everywhere));
            let focus = std::mem::take(&mut self.focus_search);
            event = search_bar(ui, SearchBar { typed: &mut search.typed, place: playlist, focus });
            if filter_menu(ui, &browse.facets, &mut browse.filter) {
                browse.apply_filter(ui, shared);
            }
        });
        if let Some(error) = &browse.filter_error {
            problem(ui, error);
        }
        match event {
            Some(SearchEvent::Typed) if search.typed.is_empty() => self.leave_results(ui, shared, browse),
            Some(SearchEvent::Play) if search.is_on(browse) => search.play_first(ui, shared),
            Some(SearchEvent::Enter) if search.is_on(browse) => self.focus_results = true,
            Some(SearchEvent::Enter | SearchEvent::Leave) => self.focus_table = true,
            Some(SearchEvent::Typed | SearchEvent::Play) | None => {}
        }
        let on = search.is_on(browse);
        if on {
            search.look(ui, shared, browse);
        } else {
            search.rest();
        }
        on
    }

    /// From a list of results, back to where they are from.
    fn leave_results(&mut self, ui: &Ui<'_>, shared: &Shared, browse: &mut Browse) {
        if browse.source.words().is_some() {
            let from = browse.source.playlist().map(|name| Source::Playlist(name.to_owned()));
            browse.open(ui, shared, from.unwrap_or(Source::Library));
        }
    }

    /// What was found for the words that are typed; what is there stays until something new is known.
    pub(super) fn results(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, songs: &mut Songs<'_>) {
        let search = &mut *songs.search;
        if let Some(error) = &search.found.error {
            problem(ui, error);
        }
        let Some(mut found) = search.found.value.take() else {
            waiting(ui, search.found.loading, search.reading);
            return;
        };
        if found.groups.is_empty() {
            if search.is_settled() {
                self.nothing_found(ui, shared, songs, &found.words);
            } else {
                waiting(ui, true, search.reading);
            }
        } else {
            self.groups(ui, shared, songs, &mut found);
        }
        songs.search.found.value = Some(found);
    }

    fn groups(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, songs: &mut Songs<'_>, found: &mut Found) {
        summary(ui, found, &mut songs.search.typed);
        let Songs { browse, search, player, width, .. } = songs;
        let to_songs = std::mem::take(&mut self.focus_results);
        let (menu_open, mut opened) = (self.menu, false);
        let results = ui.scroll().fill().gap(space::LARGE).children(|ui| {
            // Both ways need `shared`, but never at once.
            let cell = std::cell::RefCell::new(&mut *shared);
            search_results(
                ui,
                &mut found.groups,
                search.only,
                |ui, file| cell.borrow_mut().covers.track(ui, file, size::COVER_ROW),
                |ui, hits| {
                    song_rows(ui, &mut cell.borrow_mut(), hits, (player, *width, menu_open), &mut opened)
                },
            )
        });
        self.menu = opened;
        if to_songs && let Some(first) = &results.first {
            ui.focus(first);
        }
        match results.event {
            Some(ResultsEvent::All(Kind::Songs | Kind::Lyrics)) => {
                let source = Source::search(found.searched(), search.within(&browse.source));
                shared.later(ui, |model, ui| model.open(ui, source));
            }
            Some(ResultsEvent::All(kind)) => search.only = Some(kind),
            Some(ResultsEvent::Few) => search.only = None,
            Some(ResultsEvent::Open(kind, named)) => {
                if let Some(source) = kind.source(&named) {
                    shared.later(ui, |model, ui| model.open(ui, source));
                }
            }
            None => {}
        }
    }

    /// No search ends without something to do next.
    fn nothing_found(&mut self, ui: &mut Ui<'_>, shared: &Shared, songs: &mut Songs<'_>, words: &str) {
        let Songs { browse, search, .. } = songs;
        let filtered = !browse.applied_filter.is_empty();
        match nothing_found(ui, words, search.within(&browse.source), filtered) {
            Some(NextStep::Everywhere) => search.everywhere = true,
            Some(NextStep::ClearFilter) => browse.clear_filter(ui, shared),
            Some(NextStep::Download) => self.download = Some(words.to_owned()),
            None => {}
        }
    }
}

/// How much was found, and for what. A screen reader says it when it changes.
fn summary(ui: &mut Ui<'_>, found: &Found, typed: &mut String) {
    let total = found.total();
    let results = if total == 1 { "1 result".to_owned() } else { format!("{total} results") };
    let Some(corrected) = &found.corrected else {
        let text = format!("{results} for “{}”", found.words);
        ui.text(&text).muted().tabular_nums(true).aria_role(Role::Status).aria_label(&text);
        return;
    };
    let text = format!("No results for “{}”. Showing {results} for “{corrected}”.", found.words);
    let button = format!("Search for {corrected}");
    if notice_line(ui, &text, &button, &button) {
        typed.clone_from(corrected);
    }
}

/// While nothing is known yet; `reading` is how far musicctl is with the files of the library.
fn waiting(ui: &mut Ui<'_>, loading: bool, reading: Option<(u64, u64)>) {
    match reading {
        Some((done, total)) if loading => {
            let about = format!("{done} of {total}");
            empty(ui, IconName::Music, "Reading your library…", &about);
        }
        _ if loading => {
            ui.empty("Searching…").children(|ui| {
                ui.spinner();
            });
        }
        _ => {}
    }
}

/// Songs that were found, which work like those of any list. `opened` is set while their menu is open.
fn song_rows(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    hits: &mut Browse,
    (player, width, menu_open): (&Player, f32, bool),
    opened: &mut bool,
) -> Response {
    let table = TrackTable {
        tracks: hits.tracks.value.as_deref().unwrap_or_default(),
        numbered: false,
        lyrics: hits.shown().iter().any(|track| !track.line.is_empty()),
        sortable: false,
        menu_open,
        order: None,
        width,
    };
    let covers = &mut shared.covers;
    let events = table.show(ui, &mut hits.selection, &mut hits.cursor, player.current(), |ui, file| {
        covers.track(ui, file, size::COVER_ROW)
    });
    if let Some(row) = events.activated {
        hits.play_from(ui, shared, row);
    }
    let mut action = None;
    let actions = actions(hits, shared);
    ui.context_menu(&events.response).children(|ui| {
        *opened = true;
        action = actions.menu(ui);
    });
    if let Some(action) = action {
        act(ui, shared, hits, action);
    }
    events.response
}
