//! The playlists that pass the filters, as cards or in a table, and what is done to those that are selected.

use cpui::{Date, Ui};

use super::{nothing, offer, plays_note};
use crate::components::daily_row::DailyEvent;
use crate::components::menus::playlists::PlaylistsMenu;
use crate::components::menus::rows::all_or_none;
use crate::components::own_keys::are_keys_kept;
use crate::components::playlist_card::CardEvent;
use crate::components::playlist_grid::{GridEvent, PlaylistGrid};
use crate::components::playlist_table::{PlaylistTable, TableEvent};
use crate::components::selection_bar::{Barred, playlist_bar};
use crate::nav::Command;
use crate::state::asked::PlaylistsAction;
use crate::state::covers::Covers;
use crate::state::daily::{Daily, Today};
use crate::state::dragging::{Deed, Draggable, Dragged};
use crate::state::library::{Playlist, Source};
use crate::state::overview::{Overview, View, daily_first};
use crate::state::player::Player;
use crate::state::selection::Selection;
use crate::state::shared::Shared;
use crate::state::trail::Scrolled;
use crate::theme::size;

/// What was done to the playlists.
pub enum Done {
    One(String, CardEvent),
    All(Vec<String>, PlaylistsAction),
    /// The pointer carries this from now on.
    Lifted(Option<Box<Dragged>>),
    Drop(Deed),
    Daily(DailyEvent),
}

/// What both ways to show them need.
struct Shown<'a> {
    playlists: &'a [&'a Playlist],
    known: &'a [Playlist],
    covers: &'a mut Covers,
    scrolled: &'a mut Scrolled,
    player: &'a Player,
    dragged: Option<&'a Dragged>,
    locked: bool,
    /// The keyboard is to go to them.
    focus: bool,
    width: f32,
}

/// The playlists, and the bar for those that are selected. What a filter hides is selected no longer.
///
/// The plays of these are read for the sidebar already.
pub fn playlists(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    overview: &mut Overview,
    daily: &Daily,
    player: &Player,
    width: f32,
) -> Option<Done> {
    let offer = offer(overview, daily, shared);
    let Shared { playlists, covers, editing, here, dragged, likes, .. } = shared;
    let known = playlists.value.as_deref().unwrap_or_default();
    let mut all = overview.shown(known, likes.playlist());
    let days = if overview.look.view == View::Cards { daily_first(&mut all) } else { 0 };
    let focus = overview.selection.recall(&all) || std::mem::take(&mut overview.focus);
    if all.is_empty() && offer.is_none() {
        nothing(ui, overview);
        return None;
    }
    all_or_none(ui, &all, &mut overview.selection);
    overview.selection.held = false;
    let (locked, scrolled, dragged) = (*editing, &mut here.scrolled, dragged.as_ref());
    let shown = Shown { playlists: &all, known, covers, scrolled, player, dragged, locked, focus, width };
    let event = match overview.look.view {
        View::Cards => shown.cards(ui, overview, (days, offer)),
        View::Table => shown.table(ui, overview),
    };
    let asked = bar(ui, (&all, &mut overview.selection), known, locked)
        .or_else(|| deletes(ui, &overview.selection, locked).then_some(PlaylistsAction::Delete));
    plays_note(ui, overview, overview.look.order.key.needs_plays());
    let done = asked.map(GridEvent::Selected).or(event).map(|event| name(&all, overview, event));
    overview.selection.remember(&all);
    done
}

impl Shown<'_> {
    fn cards(
        self,
        ui: &mut Ui<'_>,
        overview: &mut Overview,
        (daily, offer): (usize, Option<Today<'_>>),
    ) -> Option<GridEvent> {
        let Shown { playlists, known, covers, scrolled, player, dragged, locked, focus, width } = self;
        let (key, today) = (overview.look.order.key, Date::today());
        let grid = PlaylistGrid { daily, playlists, known, key, today, offer, width, locked, focus, dragged };
        let art = |ui: &Ui<'_>, playlist: &Playlist| {
            covers.mosaic(ui, playlist.front.iter().map(String::as_str), size::COVER_CARD)
        };
        grid.show(ui, &mut overview.selection, scrolled, art, |playlist| playing(player, playlist))
    }

    fn table(self, ui: &mut Ui<'_>, overview: &mut Overview) -> Option<GridEvent> {
        let Shown { playlists, known, covers, scrolled, player, dragged, locked, focus, width } = self;
        let order = overview.look.order;
        let table = PlaylistTable { playlists, known, order, locked, width, focus, dragged };
        let art = |ui: &Ui<'_>, it: &Playlist| covers.playlist(ui, &it.front, size::COVER_ROW);
        let playing = |playlist: &Playlist| playing(player, playlist);
        Some(match table.show(ui, &mut overview.selection, scrolled, art, playing)? {
            TableEvent::Sorted(key) => {
                overview.look.order = order.turned(key);
                return None;
            }
            TableEvent::Card(name, event) => GridEvent::Card(name, event),
            TableEvent::Selected(action) => GridEvent::Selected(action),
            TableEvent::Dragged(row) => GridEvent::Dragged(row),
            TableEvent::Drop(deed) => GridEvent::Drop(deed),
        })
    }
}

fn playing(player: &Player, playlist: &Playlist) -> Option<bool> {
    player.plays(&Source::Playlist(playlist.name.clone()))
}

/// Whether the key to delete them was pressed, wherever the keyboard is on the page.
fn deletes(ui: &Ui<'_>, selection: &Selection, locked: bool) -> bool {
    !are_keys_kept() && ui.action(Command::Remove) && !locked && !selection.is_empty()
}

/// What can be done with several.
fn bar(
    ui: &mut Ui<'_>,
    (all, selection): (&[&Playlist], &mut Selection),
    known: &[Playlist],
    locked: bool,
) -> Option<PlaylistsAction> {
    if !selection.has_bar() {
        return None;
    }
    match playlist_bar(ui, &PlaylistsMenu::of((all, selection), known, locked))? {
        Barred::Did(action) => Some(action),
        Barred::Clear => {
            selection.clear();
            None
        }
    }
}

/// Names what is selected. When it goes, the one beside it is selected and gets the keyboard.
fn name(all: &[&Playlist], overview: &mut Overview, event: GridEvent) -> Done {
    match event {
        GridEvent::Card(name, event) => Done::One(name, event),
        GridEvent::Dragged(row) => Done::Lifted(all.lift(row, &overview.selection).map(Box::new)),
        GridEvent::Drop(deed) => Done::Drop(deed),
        GridEvent::Daily(event) => Done::Daily(event),
        GridEvent::Selected(action) => {
            let selection = &mut overview.selection;
            let names = selection.iter().filter_map(|&row| all.get(row)).map(|it| it.name.clone()).collect();
            if action == PlaylistsAction::Delete {
                selection.leave(all.len(), |_| true);
                if let Some(row) = selection.cursor {
                    selection.click(row, false, false);
                }
                overview.focus = true;
            }
            Done::All(names, action)
        }
    }
}
