//! All playlists on one page.

use cpui::{Date, IconName, Ui};

use super::discover::daily::carry_out;
use super::playlists::Playlists;
use crate::args;
use crate::components::empty::empty_with;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::new_smart_menu::new_smart_menu;
use crate::components::playlist_card::CardEvent;
use crate::components::playlist_grid::{GridEvent, PlaylistGrid, waiting_cards};
use crate::components::playlist_menu::LibraryEvent;
use crate::components::playlist_table::{PlaylistTable, TableEvent};
use crate::components::problem::problem;
use crate::components::sort_menu::{SortOption, sort_menu};
use crate::nav::{Command, Page};
use crate::state::daily::{Daily, Today};
use crate::state::library::{Kind, Playlist, Source};
use crate::state::overview::{Overview, View, daily_first};
use crate::state::player::Player;
use crate::state::playlist_order::PlaylistKey;
use crate::state::shared::Shared;
use crate::state::smart::Smart;
use crate::state::sorting::{Key, Order};
use crate::theme::{size, space};

/// What each kind is called, and what is said when there is none of it.
const KINDS: [(Option<Kind>, &str, &str); 5] = [
    (None, "All", ""),
    (Some(Kind::Own), "Mine", "You made no playlist yourself yet"),
    (Some(Kind::Smart), "Smart", "No playlist is filled by a rule yet"),
    (Some(Kind::Daily), "Daily", "No recommendations for a day yet"),
    (Some(Kind::Followed), "Followed", "No playlist is copied from a service yet"),
];

/// What this page shows and changes, besides the playlists.
pub struct Around<'a> {
    pub overview: &'a mut Overview,
    pub daily: &'a mut Daily,
    pub smart: &'a mut Smart,
    pub player: &'a Player,
    /// They do what the menus ask for.
    pub dialogs: &'a mut Playlists,
    /// Width of the page.
    pub width: f32,
}

pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, around: Around<'_>) {
    let Around { overview, daily, smart, player, dialogs, width } = around;
    let known = shared.playlists.value.as_ref().map(Vec::len);
    // One button stands out: that of today's playlist, if there is one.
    let quiet = offer(overview, daily, shared).is_some_and(|today| today.is_open());
    if let Some(event) = top(ui, shared, smart, known.is_some_and(|count| count > 0), quiet) {
        dialogs.on_library(ui, shared, event);
    }
    match known {
        None if shared.playlists.error.is_some() => loaded(ui, &shared.playlists, |_, _| {}),
        None => {
            toolbar(ui, overview);
            waiting_cards(ui, width);
        }
        Some(0) => {
            if let Some(event) = begin(ui) {
                dialogs.on_library(ui, shared, event);
            }
        }
        Some(_) => {
            toolbar(ui, overview);
            match playlists(ui, shared, overview, daily, player, width) {
                Some(GridEvent::Card(name, event)) => on_card(ui, shared, dialogs, name, event),
                Some(GridEvent::Daily(event)) => carry_out(ui, shared, daily, Some(event)),
                None => {}
            }
        }
    }
}

/// The title with the buttons for new playlists, if there are some already.
fn top(
    ui: &mut Ui<'_>,
    shared: &Shared,
    smart: &mut Smart,
    buttons: bool,
    quiet: bool,
) -> Option<LibraryEvent> {
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        ui.column().w_fill().children(|ui| header(ui, "Playlists", ""));
        smart_playlists(ui, shared, smart);
        if buttons { new_and_import(ui, quiet) } else { None }
    })
}

/// The ways to the rules that fill playlists.
fn smart_playlists(ui: &mut Ui<'_>, shared: &Shared, smart: &mut Smart) {
    smart.read(ui, shared);
    smart.read_starters(ui, shared);
    let known = smart.rules.value.as_deref().unwrap_or_default();
    let starters = smart.starters.value.as_deref().unwrap_or_default();
    if ui.button("Rules").icon(IconName::Star).ghost().tooltip("Smart playlists and their rules").clicked() {
        shared.later(ui, |model, _| model.page = Page::Smart);
    }
    let new = ui.button("New smart playlist").icon(IconName::Plus).outline().response();
    if let Some(rule) = new_smart_menu(ui, &new, starters, known) {
        shared.later(ui, |model, _| {
            model.smart.write(rule, true);
            model.page = Page::Smart;
        });
    }
}

/// `quiet`: another button stands out.
fn new_and_import(ui: &mut Ui<'_>, quiet: bool) -> Option<LibraryEvent> {
    let new = ui.button("New playlist").icon(IconName::Plus);
    let new = if quiet { new.outline() } else { new.primary() }.clicked();
    let import = ui.button("Import").icon(IconName::Download).outline().clicked();
    new.then_some(LibraryEvent::New).or(import.then_some(LibraryEvent::Import))
}

/// What to do where there is no playlist yet.
fn begin(ui: &mut Ui<'_>) -> Option<LibraryEvent> {
    let about = "A playlist keeps songs together, in the order you want. Make one, import a file, or get \
                 those that you have on a service.";
    let mut event = None;
    empty_with(ui, IconName::Layers, "No playlists yet", about, |ui| {
        ui.flow().w_fill().gap(space::SMALL).justify_center().children(|ui| {
            event = new_and_import(ui, false);
            if ui.button("Connect Spotify or YouTube Music").icon(IconName::Link).outline().clicked() {
                ui.trigger(Command::Accounts);
            }
        });
    });
    event
}

/// What is shown, in which order and how. Wraps where the window is narrow.
fn toolbar(ui: &mut Ui<'_>, overview: &mut Overview) {
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        let filter = ui.text_input(&mut overview.filter).placeholder("Filter by name…").clearable();
        filter.aria_label("Filter by name").icon(IconName::Search).w(size::INPUT_FILTER);
        let order = overview.look.order;
        let options: Vec<_> = PlaylistKey::all()
            .map(|key| SortOption { key, name: key.name(), about: None, directions: key.directions() })
            .collect();
        let chosen = sort_menu(ui, &options, (order.key, order.reversed), order.is_descending());
        if let Some((key, reversed)) = chosen {
            overview.look.order = Order { key, reversed };
        }
        ui.segmented(&mut overview.look.view).aria_label("Show as").children(|group| {
            group.item(View::Cards, "Cards");
            group.item(View::Table, "Table");
        });
        ui.segmented(&mut overview.kind).aria_label("Kind").children(|group| {
            for (kind, name, _) in KINDS {
                group.item(kind, name);
            }
        });
    });
}

/// The playlists that pass the filters. Returns what was done to which one.
fn playlists(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    overview: &mut Overview,
    daily: &Daily,
    player: &Player,
    width: f32,
) -> Option<GridEvent> {
    let needs_plays = overview.look.order.key.needs_plays();
    if needs_plays || overview.look.view == View::Table {
        overview.read_plays(ui, shared);
    }
    let offer = offer(overview, daily, shared);
    let Shared { playlists, covers, editing, .. } = shared;
    let known = playlists.value.as_deref_mut().unwrap_or_default();
    overview.note_plays(known);
    let shown = overview.shown(known);
    if shown.is_empty() && offer.is_none() {
        nothing(ui, overview);
        return None;
    }
    let playing = |playlist: &Playlist| player.plays(&Source::Playlist(playlist.name.clone()));
    let event = match overview.look.view {
        View::Cards => {
            let (daily, others) = daily_first(shown);
            let (key, today) = (overview.look.order.key, Date::today());
            let grid =
                PlaylistGrid { daily: &daily, others: &others, key, today, offer, width, locked: *editing };
            let art = |ui: &Ui<'_>, playlist: &Playlist| {
                covers.mosaic(ui, playlist.front.iter().map(String::as_str), size::COVER_CARD)
            };
            grid.show(ui, art, playing)
        }
        View::Table => {
            let table =
                PlaylistTable { playlists: &shown, order: overview.look.order, locked: *editing, width };
            let event = table.show(ui, |ui, it| covers.playlist(ui, &it.front, size::COVER_ROW), playing);
            on_table(overview, event)
        }
    };
    plays_note(ui, overview, needs_plays);
    event
}

/// Sorts by the name of a column; what was done to a playlist goes on.
fn on_table(overview: &mut Overview, event: Option<TableEvent>) -> Option<GridEvent> {
    match event? {
        TableEvent::Sorted(key) => {
            overview.look.order = overview.look.order.turned(key);
            None
        }
        TableEvent::Card(name, event) => Some(GridEvent::Card(name, event)),
    }
}

/// What to say about today's playlist while there is none. Who never wanted one is asked only among the daily
/// ones.
fn offer<'a>(overview: &Overview, daily: &'a Daily, shared: &Shared) -> Option<Today<'a>> {
    let fits = overview.look.view == View::Cards && overview.filter.trim().is_empty();
    let today = daily.today(shared).filter(|_| fits)?;
    match (overview.kind, &today) {
        (_, Today::Ready(_)) | (None, Today::Off(_)) => None,
        (None | Some(Kind::Daily), _) => Some(today),
        _ => None,
    }
}

/// Why nothing is shown, and a way back.
fn nothing(ui: &mut Ui<'_>, overview: &mut Overview) {
    let filter = overview.filter.trim();
    let (title, button) = if filter.is_empty() {
        let kind = KINDS.iter().find(|(kind, ..)| *kind == overview.kind);
        (kind.map_or(String::new(), |(_, _, none)| (*none).to_owned()), "Show all playlists")
    } else {
        (format!("No playlist is called “{filter}”"), "Clear the filter")
    };
    let cleared = ui.empty(title).icon(IconName::Layers).children(|ui| ui.button(button).outline().clicked());
    if cleared {
        overview.clear_filters();
    }
}

/// How it is with the plays, below the playlists: nothing above them moves.
fn plays_note(ui: &mut Ui<'_>, overview: &Overview, sorted: bool) {
    if let Some(error) = &overview.plays.error {
        problem(ui, error);
    } else if sorted && overview.plays.value.is_none() {
        ui.text("Reading what you played…").muted().text_sm();
    }
}

fn on_card(ui: &mut Ui<'_>, shared: &mut Shared, dialogs: &mut Playlists, name: String, event: CardEvent) {
    match event {
        CardEvent::Open => shared.later(ui, |model, ui| model.open(ui, Source::Playlist(name))),
        CardEvent::Play => shared.play(ui, args!["play", "--background", "--", name.as_str()]),
        CardEvent::Menu(event) => dialogs.on_playlist(ui, shared, &name, event),
    }
}
