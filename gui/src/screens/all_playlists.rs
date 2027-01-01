//! All playlists on one page.

use cpui::{Date, IconName, Ui};

use super::discover::daily::carry_out;
use crate::components::back_button::back_button;
use crate::components::empty::empty_with;
use crate::components::loaded::loaded;
use crate::components::menus::playlist::library_menu;
use crate::components::menus::{Spot, menu_on};
use crate::components::new_smart_menu::new_smart_menu;
use crate::components::own_keys::keep_keys;
use crate::components::playlist_card::CardEvent;
use crate::components::playlist_grid::{GridEvent, PlaylistGrid, waiting_cards};
use crate::components::playlist_table::{PlaylistTable, TableEvent};
use crate::components::problem::problem_with_help;
use crate::components::reading::waiting;
use crate::components::sort_menu::{SortOption, sort_menu};
use crate::nav::{Command, Page};
use crate::state::asked::{LibraryAction, SongAction};
use crate::state::daily::{Daily, Today};
use crate::state::library::{Kind, Playlist, Source};
use crate::state::overview::{Overview, View, daily_first};
use crate::state::player::Player;
use crate::state::playlist_order::PlaylistKey;
use crate::state::playlists::Target;
use crate::state::shared::Shared;
use crate::state::smart::Smart;
use crate::state::sorting::{Key, Order};
use crate::theme::{DISPLAY, grown, size, space};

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
    /// Width of the page.
    pub width: f32,
}

/// One button stands out: that of today's playlist, if there is one.
pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, around: Around<'_>) {
    let Around { overview, daily, smart, player, width } = around;
    let known = shared.playlists.value.as_ref().map(Vec::len);
    let quiet = offer(overview, daily, shared).is_some_and(|today| today.is_open());
    if let Some(event) =
        top(ui, shared, (smart, overview.look.order), (known.is_some_and(|count| count > 0), quiet))
    {
        shared.later(ui, |model, ui| model.on_library(ui, event));
    }
    match known {
        None if shared.playlists.error.is_some() => loaded(ui, &shared.playlists, |_, _| {}),
        None => {
            toolbar(ui, overview);
            if let Some(progress) = shared.reading.now(ui) {
                waiting(ui, Some(progress));
            }
            waiting_cards(ui, width);
        }
        Some(0) => {
            if let Some(event) = begin(ui) {
                shared.later(ui, |model, ui| model.on_library(ui, event));
            }
        }
        Some(_) => {
            toolbar(ui, overview);
            match playlists(ui, shared, overview, daily, player, width) {
                Some(GridEvent::Card(name, event)) => on_card(ui, shared, name, event),
                Some(GridEvent::Drop(name)) => {
                    shared.drop_on(ui, SongAction::Add(Target::Existing(name)));
                }
                Some(GridEvent::Daily(event)) => carry_out(ui, shared, daily, Some(event)),
                None => {}
            }
        }
    }
}

/// The title with the buttons for new playlists, if there are some already, and the menu for all.
/// `quiet`: another button stands out.
fn top(
    ui: &mut Ui<'_>,
    shared: &Shared,
    (smart, order): (&mut Smart, Order<PlaylistKey>),
    (buttons, quiet): (bool, bool),
) -> Option<LibraryAction> {
    let row = ui.row().w_fill().gap(space::SMALL).items_center();
    let (used, row) = row.children_with_response(|ui| {
        back_button(ui, shared.here.back.as_deref());
        ui.title("Playlists").font(DISPLAY).font_bold();
        ui.flow().w_fill().gap(space::SMALL).justify_end().children(|ui| {
            smart_playlists(ui, shared, smart);
            if buttons { new_and_import(ui, quiet) } else { None }
        })
    });
    menu_on(ui, Spot::of(&row), || library_menu(order)).event.or(used)
}

/// The ways to the rules that fill playlists.
fn smart_playlists(ui: &mut Ui<'_>, shared: &Shared, smart: &mut Smart) {
    smart.read(ui, shared);
    smart.read_starters(ui, shared);
    let known = smart.rules.value.as_deref().unwrap_or_default();
    let starters = smart.starters.value.as_deref().unwrap_or_default();
    if ui.button("Smart playlists").icon(IconName::Star).ghost().tooltip("The rules that fill them").clicked()
    {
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
fn new_and_import(ui: &mut Ui<'_>, quiet: bool) -> Option<LibraryAction> {
    let new = ui.button("New playlist").icon(IconName::Plus);
    let new = if quiet { new.outline() } else { new.primary() }.clicked();
    let import = ui.button("Import").icon(IconName::Download).outline().clicked();
    new.then_some(LibraryAction::New).or(import.then_some(LibraryAction::Import))
}

/// What to do where there is no playlist yet.
fn begin(ui: &mut Ui<'_>) -> Option<LibraryAction> {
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
        let width = grown(&ui.theme(), size::INPUT_FILTER);
        let filter = ui.text_input(&mut overview.filter).placeholder("Filter by name…").clearable();
        keep_keys(&filter.aria_label("Filter by name").icon(IconName::Search).w(width).response());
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
///
/// The plays of these are read for the sidebar already.
fn playlists(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    overview: &mut Overview,
    daily: &Daily,
    player: &Player,
    width: f32,
) -> Option<GridEvent> {
    let offer = offer(overview, daily, shared);
    let Shared { playlists, covers, editing, here, dragged, likes, .. } = shared;
    let dragged = dragged.as_ref();
    let shown = overview.shown(playlists.value.as_deref().unwrap_or_default(), likes.playlist());
    if shown.is_empty() && offer.is_none() {
        nothing(ui, overview);
        return None;
    }
    let playing = |playlist: &Playlist| player.plays(&Source::Playlist(playlist.name.clone()));
    let event = match overview.look.view {
        View::Cards => {
            let (daily, others) = daily_first(shown);
            let (key, today, locked) = (overview.look.order.key, Date::today(), *editing);
            let grid =
                PlaylistGrid { daily: &daily, others: &others, key, today, offer, width, locked, dragged };
            let art = |ui: &Ui<'_>, playlist: &Playlist| {
                covers.mosaic(ui, playlist.front.iter().map(String::as_str), size::COVER_CARD)
            };
            grid.show(ui, &mut here.scrolled, art, playing)
        }
        View::Table => {
            let (order, locked) = (overview.look.order, *editing);
            let table = PlaylistTable { playlists: &shown, order, locked, width, dragged };
            let art = |ui: &Ui<'_>, it: &Playlist| covers.playlist(ui, &it.front, size::COVER_ROW);
            on_table(overview, table.show(ui, &mut here.scrolled, art, playing))
        }
    };
    plays_note(ui, overview, overview.look.order.key.needs_plays());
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
        TableEvent::Drop(name) => Some(GridEvent::Drop(name)),
    }
}

/// What to say about today's playlist while there is none. Who never wanted one is asked only among the daily
/// ones.
fn offer<'a>(overview: &Overview, daily: &'a Daily, shared: &Shared) -> Option<Today<'a>> {
    let fits = overview.look.view == View::Cards && overview.filter.trim().is_empty();
    let today = daily.today(shared).filter(|_| fits)?;
    match (overview.kind, &today) {
        (_, Today::Ready(_)) | (None, Today::Off { .. } | Today::Saved | Today::NotChosen) => None,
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
        problem_with_help(ui, error);
    } else if sorted && overview.plays.value.is_none() {
        ui.text("Reading what you played…").muted().text_sm();
    }
}

/// Does what was asked of the playlist `name`.
pub(super) fn on_card(ui: &mut Ui<'_>, shared: &mut Shared, name: String, event: CardEvent) {
    match event {
        CardEvent::Open => shared.later(ui, |model, ui| model.open(ui, Source::Playlist(name))),
        CardEvent::Play => shared.play_playlist(ui, &name, &[]),
        CardEvent::Menu(event) => {
            shared.later(ui, move |model, ui| model.on_playlist(ui, &name, event));
        }
    }
}
