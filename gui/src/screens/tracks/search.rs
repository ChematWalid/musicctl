//! The search above the songs, and what it finds while somebody types.

use cpui::accesskit::Role;
use cpui::{Response, Theme, Ui};

use super::actions::{act, actions, use_songs};
use super::{Songs, Tracks};
use crate::components::back_button::back_button;
use crate::components::filter_menu::filter_menu;
use crate::components::menus::menu_on;
use crate::components::nothing_found::{NextStep, nothing_found};
use crate::components::notice_line::notice_line;
use crate::components::problem::{problem, problem_with_help};
use crate::components::reading::waiting;
use crate::components::search_bar::{SearchBar, SearchEvent, search_bar};
use crate::components::search_results::{ResultsEvent, search_results, widened};
use crate::components::track_table::TrackTable;
use crate::state::asked::Wish;
use crate::state::browse::Browse;
use crate::state::library::Source;
use crate::state::picked::Picked;
use crate::state::player::Player;
use crate::state::reading::Progress;
use crate::state::search::{Found, Kind};
use crate::state::selection::Selection;
use crate::state::shared::Shared;
use crate::theme::{size, space, track_row};

impl Tracks {
    /// The field, and the filter beside it. Returns whether the results take the place of the list.
    pub(super) fn search(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, songs: &mut Songs<'_>) -> bool {
        let Songs { browse, search, .. } = songs;
        let mut event = None;
        ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
            if browse.source != Source::Library {
                back_button(ui, shared.here.back.as_deref());
            }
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
    pub(super) fn leave_results(&mut self, ui: &Ui<'_>, shared: &Shared, browse: &mut Browse) {
        if browse.source.words().is_some() {
            let from = browse.source.playlist().map(|name| Source::Playlist(name.to_owned()));
            browse.open(ui, shared, from.unwrap_or(Source::Library));
        }
    }

    /// What was found for the words that are typed; what is there stays until something new is known.
    pub(super) fn results(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, songs: &mut Songs<'_>) {
        let reading = shared.reading.now(ui);
        let search = &mut *songs.search;
        if let Some(error) = &search.found.error {
            problem_with_help(ui, error);
        }
        let Some(mut found) = search.found.value.take() else {
            searching(ui, search.found.loading, reading);
            return;
        };
        if found.groups.is_empty() {
            if search.is_settled() {
                self.nothing_found(ui, shared, songs, &found.words);
            } else {
                searching(ui, true, reading);
            }
        } else {
            self.groups(ui, shared, songs, &mut found);
        }
        songs.search.found.value = Some(found);
    }

    /// Both ways need `shared`, but never at once, so it is in a cell.
    fn groups(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, songs: &mut Songs<'_>, found: &mut Found) {
        summary(ui, found, &mut songs.search.typed);
        let Songs { search, player, width, .. } = songs;
        let to_songs = std::mem::take(&mut self.focus_results);
        let (menu_open, mut opened) = (self.menu, false);
        let (results, area) = scrolling(ui, |ui| {
            let playlists = shared.known_playlists().to_vec();
            let cell = std::cell::RefCell::new(&mut *shared);
            search_results(
                ui,
                &mut found.groups,
                (search.only, &playlists),
                |ui, kind, named| match kind {
                    Kind::Playlists => cell.borrow_mut().playlist_cover(ui, &named.name, size::COVER_ROW),
                    _ => cell.borrow_mut().covers.track(ui, &named.file, size::COVER_ROW),
                },
                |ui, hits| {
                    song_rows(ui, &mut cell.borrow_mut(), hits, (player, *width, menu_open), &mut opened)
                },
            )
        });
        shared.here.scrolled.keep(ui, &area);
        self.menu = opened;
        if to_songs && let Some(first) = &results.first {
            ui.focus(first);
        }
        if let Some(event) = results.event {
            on_results(ui, shared, songs, found, event);
        }
    }

    /// No search ends without something to do next.
    fn nothing_found(&mut self, ui: &mut Ui<'_>, shared: &Shared, songs: &mut Songs<'_>, words: &str) {
        let Songs { browse, search, .. } = songs;
        let filtered = !browse.applied_filter.is_empty();
        match nothing_found(ui, words, search.within(&browse.source), filtered) {
            Some(NextStep::Everywhere) => search.everywhere = true,
            Some(NextStep::ClearFilter) => browse.clear_filter(ui, shared),
            Some(NextStep::Download) => {
                let wish = Wish::Song(words.to_owned());
                shared.later(ui, |model, _| model.wish = Some(wish));
            }
            None => {}
        }
    }
}

/// Does what was asked of the results.
fn on_results(ui: &mut Ui<'_>, shared: &Shared, songs: &mut Songs<'_>, found: &Found, event: ResultsEvent) {
    let Songs { browse, search, .. } = songs;
    match event {
        ResultsEvent::All(Kind::Songs | Kind::Lyrics) => {
            let source = Source::search(found.searched(), search.within(&browse.source));
            shared.later(ui, |model, ui| model.open(ui, source));
        }
        ResultsEvent::All(kind) => search.only = Some(kind),
        ResultsEvent::Few => search.only = None,
        ResultsEvent::Open(source) => shared.later(ui, |model, ui| model.open(ui, source)),
        ResultsEvent::Songs(source, action) => {
            shared.later(ui, |model, ui| model.on_songs(ui, &Picked::all(source), action));
        }
        ResultsEvent::Playlist(name, action) => {
            shared.later(ui, move |model, ui| model.on_playlist(ui, &name, action));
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

/// While nothing is known yet; `reading` is how far Tarab is with the files of the library.
fn searching(ui: &mut Ui<'_>, loading: bool, reading: Option<Progress>) {
    match reading {
        Some(_) if loading => waiting(ui, reading),
        _ if loading => {
            ui.empty("Searching…").children(|ui| {
                ui.spinner();
            });
        }
        _ => {}
    }
}

/// Songs that were found, which work like those of any list. `opened` is set while their menu is open.
///
/// A ring around all songs would be cut: `follow_focus` draws one around the row.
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
        likes: Some(&shared.likes),
        lyrics: hits.shown().iter().any(|track| !track.line.is_empty()),
        place: None,
        dragged: shared.dragged.as_ref(),
        menu_open,
        order: None,
        width,
    };
    let covers = &mut shared.covers;
    let t = ui.theme();
    let ringless = Theme { ring: t.ring.alpha(0.0), ..t };
    let events = ui.with_theme(ringless, |ui| {
        table.show(ui, &mut hits.selection, player.current(), |ui, file| {
            covers.track(ui, file, size::COVER_ROW)
        })
    });
    use_songs(ui, shared, hits, &events);
    if !hits.selection.is_empty() {
        let actions = actions(hits, shared);
        let menu = menu_on(ui, events.spot(), || actions.menu());
        *opened |= menu.open;
        if let Some(action) = menu.event {
            act(ui, shared, hits, action);
        }
    }
    follow_focus(ui, hits, events.response.focused(), menu_open || *opened);
    events.response
}

/// Of all lists, only the one with the keyboard has a selected row, and a ring around it.
fn follow_focus(ui: &mut Ui<'_>, hits: &mut Browse, focused: bool, menu: bool) {
    if focused {
        let row = *hits.selection.cursor.get_or_insert(0);
        if hits.selection.is_empty() {
            hits.selection.rows.insert(row);
        }
        let (t, out) = (ui.theme(), -space::MEDIUM);
        let height = track_row(&t);
        let ring = ui.stack().absolute().top(height * row as f32 + size::TABLE_FRAME).left(out).right(out);
        let ring = ring.h(height).rounded(t.radius).border(space::HAIR, t.ring);
        ring.children(|_| {});
    } else if !menu {
        hits.selection = Selection::default();
    }
}

/// `content` in an area that scrolls, and that area. The light of its rows is not cut at the sides.
fn scrolling<R>(ui: &mut Ui<'_>, content: impl FnOnce(&mut Ui<'_>) -> R) -> (R, Response) {
    widened(ui, None, |ui| {
        ui.scroll().fill().px(space::MEDIUM).gap(space::LARGE).children_with_response(content)
    })
}
