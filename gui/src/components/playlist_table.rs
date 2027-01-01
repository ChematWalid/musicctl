//! Playlists in rows, to compare them.

use cpui::{Align, IconName, Response, Sizing, TableResponse, Ui};

use super::bare_table::{bare, row_at, row_place};
use super::column_names::{ColumnName, column_names};
use super::cover::cover_with;
use super::cover_button::CoverButton;
use super::draggable::drag_started;
use super::drop_target::drop_on;
use super::link_text::{Look, Words};
use super::menus::playlist::PlaylistMenu;
use super::menus::playlists::PlaylistsMenu;
use super::menus::rows::{is_for_menu, row_menu_on, select_rows};
use super::playing_mark::playing_mark;
use super::playlist_card::{CardEvent, playing_time};
use super::row_hover::RowHover;
use super::song_names::title_and_artists;
use crate::nav::Command;
use crate::state::asked::PlaylistsAction;
use crate::state::covers::Art;
use crate::state::dragging::{Deed, Dragged};
use crate::state::library::{Kind, Playlist};
use crate::state::playlist_order::{PlaylistKey, when};
use crate::state::selection::Selection;
use crate::state::sorting::Order;
use crate::state::trail::Scrolled;
use crate::text::{count_tracks, long_day};
use crate::theme::{size, space, spread, track_row};

pub struct PlaylistTable<'a> {
    pub playlists: &'a [&'a Playlist],
    /// All that there are, also those that are not shown.
    pub known: &'a [Playlist],
    pub order: Order<PlaylistKey>,
    /// A playlist is being changed.
    pub locked: bool,
    /// Of the page.
    pub width: f32,
    /// The keyboard is to go to the table.
    pub focus: bool,
    /// Songs that can be dropped on a row.
    pub dragged: Option<&'a Dragged>,
}

pub enum TableEvent {
    /// Something was done to the playlist of this name.
    Card(String, CardEvent),
    /// Something was asked of all that are selected.
    Selected(PlaylistsAction),
    /// The name of the column with this was clicked.
    Sorted(PlaylistKey),
    /// The pointer carries this row from now on.
    Dragged(usize),
    /// What was dragged was dropped on a playlist.
    Drop(Deed),
}

struct Column {
    name: ColumnName<PlaylistKey>,
    /// What is in it; `None` for the names with their covers.
    text: Option<fn(&Playlist) -> String>,
    /// The width of the window from which there is room for it.
    from: f32,
}

/// A new column is an entry here. The first is the one with the covers.
const COLUMNS: [Column; 8] = [
    Column {
        name: ColumnName {
            title: "Name",
            sort: Some(PlaylistKey::Name),
            width: Sizing::FILL,
            align: Align::Start,
        },
        text: None,
        from: 0.0,
    },
    number("Songs", PlaylistKey::Tracks, size::COLUMN_SONGS, 0.0, |p| p.tracks.to_string()),
    number("Playing time", PlaylistKey::Duration, size::COLUMN_TIME, 0.0, |p| {
        playing_time(p).unwrap_or_default()
    }),
    number("Artists", PlaylistKey::Artists, size::COLUMN_SONGS, size::CREATED_FROM, |p| {
        p.artists.to_string()
    }),
    number("Plays", PlaylistKey::Plays, size::COLUMN_PLAYS, 0.0, |p| {
        p.plays.map(|plays| plays.to_string()).unwrap_or_default()
    }),
    number("Last played", PlaylistKey::LastPlayed, size::COLUMN_ADDED, 0.0, |p| match p.last_played {
        Some(at) => when(at),
        None => p.plays.map(|_| "Never".to_owned()).unwrap_or_default(),
    }),
    number("Last changed", PlaylistKey::Updated, size::COLUMN_ADDED, size::ADDED_FROM, |p| when(p.updated)),
    number("Created", PlaylistKey::Created, size::COLUMN_ADDED, size::CREATED_FROM, |p| when(p.created)),
];

const fn number(
    title: &'static str,
    key: PlaylistKey,
    width: f32,
    from: f32,
    text: fn(&Playlist) -> String,
) -> Column {
    let name = ColumnName { title, sort: Some(key), width: Sizing::Fixed(width), align: Align::End };
    Column { name, text: Some(text), from }
}

/// What is needed and noted while the rows are drawn.
struct Rowing {
    hover: RowHover,
    /// The row that the keyboard is on.
    chosen: Option<usize>,
    played: Option<usize>,
}

impl PlaylistTable<'_> {
    /// `art` tells the cover of a playlist and `playing` whether it plays; both are asked only for those on
    /// screen, or near it. `scrolled` keeps their place.
    pub fn show(
        &self,
        ui: &mut Ui<'_>,
        selection: &mut Selection,
        scrolled: &mut Scrolled,
        mut art: impl FnMut(&Ui<'_>, &Playlist) -> Art,
        playing: impl Fn(&Playlist) -> Option<bool>,
    ) -> Option<TableEvent> {
        let width = size::window(self.width) / spread(&ui.theme());
        let shown: Vec<_> = COLUMNS.iter().filter(|column| width >= column.from).collect();
        let declared: Vec<_> = shown.iter().map(|column| column.name.declare(&ui.theme())).collect();
        let height = track_row(&ui.theme());
        let before = selection.clone();
        let chosen = selection.cursor.filter(|_| selection.len() < 2);
        let mut rowing = Rowing { hover: RowHover::new(ui), chosen, played: None };
        let Selection { rows: lit, cursor, .. } = &mut *selection;
        let mut rows = |ui: &mut Ui<'_>| {
            let table = ui.table(&declared, self.playlists.len()).row_height(height).h_fill();
            table.selection(lit).selected(cursor).show(|row, i| {
                let playlist = self.playlists[i];
                row.cell(|ui| rowing.name(ui, i, playlist, &art(ui, playlist), playing(playlist)));
                for text in shown.iter().filter_map(|column| column.text) {
                    row.text(text(playlist)).muted().tabular_nums(true);
                }
            })
        };
        let (sorted, table) = ui.column().fill().children(|ui| {
            (column_names(ui, shown.iter().map(|column| column.name), self.order), bare(ui, &mut rows))
        });
        rowing.hover.keep(ui, &table);
        scrolled.keep(ui, &table.response());
        if self.focus {
            ui.focus(&table.response());
        }
        let played = rowing.played.map(|i| self.of(i, CardEvent::Play));
        let event = self.used(ui, &table, (selection, &before));
        sorted
            .map(TableEvent::Sorted)
            .or(played)
            .or(event)
            .or_else(|| self.dragged_or_dropped(ui, &table.response()))
    }

    /// A row that the pointer carries away, or what it let go on one.
    fn dragged_or_dropped(&self, ui: &mut Ui<'_>, table: &Response) -> Option<TableEvent> {
        let row = row_at(ui, table, self.playlists.len());
        if let Some(row) = drag_started(ui, row) {
            return Some(TableEvent::Dragged(row));
        }
        let row = row.filter(|_| self.dragged.is_some())?;
        drop_on(ui, self.dragged, row_place(ui, table, row), self.playlists[row]).map(TableEvent::Drop)
    }

    fn of(&self, row: usize, event: CardEvent) -> TableEvent {
        TableEvent::Card(self.playlists[row].name.clone(), event)
    }

    /// The menu of what is selected, and the keys. Returns what was chosen, or opened.
    fn used(
        &self,
        ui: &mut Ui<'_>,
        table: &TableResponse,
        (selection, before): (&mut Selection, &Selection),
    ) -> Option<TableEvent> {
        let (area, menu_open) = (table.response(), ui.local("menu", || false));
        select_rows(ui, table, self.playlists, (selection, before), menu_open);
        let opened = table.activated().filter(|_| !is_for_menu(ui, menu_open));
        let deletes = area.focused() && ui.action(Command::Remove) && !self.locked && !selection.is_empty();
        let row = selection.cursor;
        let asked = if selection.len() > 1 {
            let all = PlaylistsMenu::of((self.playlists, selection), self.known, self.locked);
            row_menu_on(ui, &area, row, |_| all.menu()).map(TableEvent::Selected)
        } else {
            let menu = |row: usize| PlaylistMenu::of(self.playlists[row], self.locked).menu();
            row_menu_on(ui, &area, row, menu).and_then(|event| Some(self.of(row?, CardEvent::Menu(event))))
        };
        let deleted = deletes.then_some(TableEvent::Selected(PlaylistsAction::Delete));
        asked.or(deleted).or_else(|| Some(self.of(opened?, CardEvent::Open)))
    }
}

impl Rowing {
    /// Cover and name of `playlist` in row `i`, and what else there is to know.
    fn name(&mut self, ui: &mut Ui<'_>, i: usize, playlist: &Playlist, art: &Art, playing: Option<bool>) {
        ui.row().fill().gap(space::MEDIUM).items_center().children(|ui| {
            cover_with(ui, art, &playlist.name, size::COVER_ROW, "", |ui| {
                if self.hover.is_on(i) || self.chosen == Some(i) {
                    let play = ui.key("play", |ui| play_button(ui, playlist));
                    self.played = play.clicked().then_some(i).or(self.played);
                    self.hover.note_button(i, &play);
                } else if let Some(playing) = playing {
                    playing_mark(ui, size::COVER_ROW, playing);
                }
            });
            title_and_artists(
                ui,
                &playlist.name,
                &[Words::plain(about(playlist))],
                Look::small(ui),
                playing.is_some(),
            );
        });
    }
}

/// It is a stop for Tab, since Enter on the row opens the playlist.
fn play_button(ui: &mut Ui<'_>, playlist: &Playlist) -> Response {
    let (name, empty) = (format!("Play {}", playlist.name), playlist.tracks == 0);
    let button = CoverButton {
        icon: IconName::Play,
        name: &name,
        tooltip: if empty { "No songs yet" } else { "Play" },
        disabled: empty,
        tab_stop: true,
    };
    button.show(ui)
}

/// Who fills it, and what is wrong with it.
fn about(playlist: &Playlist) -> String {
    let kind = match (playlist.kind, playlist.source.as_deref()) {
        (Kind::Own, _) => String::new(),
        (Kind::Smart, _) => "Smart".to_owned(),
        (Kind::Daily, _) => playlist.day.as_deref().map_or("Daily".to_owned(), long_day),
        (Kind::Followed, source) => format!("From {}", source.map_or("a service", service_name)),
    };
    let gone = match playlist.missing {
        0 => String::new(),
        count => format!("{} without a file", count_tracks(count)),
    };
    [kind, gone].into_iter().filter(|part| !part.is_empty()).collect::<Vec<_>>().join(" · ")
}

/// What people call `source`, a name as `tarab` has it.
fn service_name(source: &str) -> &str {
    match source {
        "spotify" => "Spotify",
        "ytmusic" => "YouTube Music",
        other => other,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_row_says_who_fills_the_playlist_and_what_is_gone() {
        let list = |kind, source: Option<&str>, missing| Playlist {
            kind,
            source: source.map(str::to_owned),
            missing,
            ..Playlist::default()
        };
        assert_eq!(about(&list(Kind::Own, None, 0)), "");
        assert_eq!(about(&list(Kind::Own, None, 1)), "1 song without a file");
        assert_eq!(about(&list(Kind::Smart, None, 2)), "Smart · 2 songs without a file");
        assert_eq!(about(&list(Kind::Followed, Some("ytmusic"), 0)), "From YouTube Music");
        assert_eq!(about(&list(Kind::Followed, Some("deezer"), 0)), "From deezer");
    }
}
