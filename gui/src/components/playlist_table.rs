//! Playlists in rows, to compare them.

use cpui::{Align, IconName, Response, Sizing, TableResponse, Ui};

use super::bare_table::{bare, row_at, row_place};
use super::column_names::{ColumnName, column_names};
use super::cover::cover_with;
use super::cover_button::CoverButton;
use super::drop_target::drop_target;
use super::link_text::{Look, Words};
use super::menus::playlist::PlaylistMenu;
use super::menus::rows::{hold_cursor, row_menu_on};
use super::playing_mark::playing_mark;
use super::playlist_card::{CardEvent, playing_time};
use super::row_hover::RowHover;
use super::song_names::title_and_artists;
use crate::state::covers::Art;
use crate::state::dragging::Dragged;
use crate::state::library::{Kind, Playlist};
use crate::state::playlist_order::{PlaylistKey, when};
use crate::state::sorting::Order;
use crate::state::trail::Scrolled;
use crate::text::{count_tracks, long_day};
use crate::theme::{growth, size, space, track_row};

pub struct PlaylistTable<'a> {
    pub playlists: &'a [&'a Playlist],
    pub order: Order<PlaylistKey>,
    /// A playlist is being changed.
    pub locked: bool,
    /// Of the page.
    pub width: f32,
    /// Songs that can be dropped on a row.
    pub dragged: Option<&'a Dragged>,
}

pub enum TableEvent {
    /// Something was done to the playlist of this name.
    Card(String, CardEvent),
    /// The name of the column with this was clicked.
    Sorted(PlaylistKey),
    /// The dragged songs were dropped on the playlist of this name.
    Drop(String),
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
    ///
    /// The chosen row is kept by name: another order moves it.
    pub fn show(
        &self,
        ui: &mut Ui<'_>,
        scrolled: &mut Scrolled,
        mut art: impl FnMut(&Ui<'_>, &Playlist) -> Art,
        playing: impl Fn(&Playlist) -> Option<bool>,
    ) -> Option<TableEvent> {
        let width = size::window(self.width) / growth(&ui.theme());
        let shown: Vec<_> = COLUMNS.iter().filter(|column| width >= column.from).collect();
        let declared: Vec<_> = shown.iter().map(|column| column.name.declare(&ui.theme())).collect();
        let height = track_row(&ui.theme());
        let name: Option<String> = ui.local("chosen", || None);
        let chosen = self.playlists.iter().position(|playlist| Some(&playlist.name) == name.as_ref());
        let (mut cursor, mut rowing) = (chosen, Rowing { hover: RowHover::new(ui), chosen, played: None });
        let mut rows = |ui: &mut Ui<'_>| {
            let table = ui.table(&declared, self.playlists.len()).row_height(height).h_fill();
            table.selected(&mut cursor).show(|row, i| {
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
        let played = rowing.played.map(|i| self.of(i, CardEvent::Play));
        let event = self.menu(ui, &table, (cursor, chosen));
        sorted.map(TableEvent::Sorted).or(played).or(event).or_else(|| self.dropped(ui, &table.response()))
    }

    fn dropped(&self, ui: &Ui<'_>, table: &Response) -> Option<TableEvent> {
        let row = row_at(ui, table, self.playlists.len()).filter(|_| self.dragged.is_some())?;
        let (playlist, area) = (self.playlists[row], row_place(ui, table, row));
        let dropped = drop_target(ui, self.dragged, area, |dragged| dragged.to(playlist));
        dropped.then(|| TableEvent::Drop(playlist.name.clone()))
    }

    fn of(&self, row: usize, event: CardEvent) -> TableEvent {
        TableEvent::Card(self.playlists[row].name.clone(), event)
    }

    /// The menu of the row `cursor`, which was at `before`. Returns what was chosen, or opened.
    fn menu(
        &self,
        ui: &mut Ui<'_>,
        table: &TableResponse,
        (mut cursor, before): (Option<usize>, Option<usize>),
    ) -> Option<TableEvent> {
        let area = table.response();
        let in_menu = hold_cursor(ui, &area, self.playlists.len(), (&mut cursor, before));
        let menu = |row: usize| PlaylistMenu::of(self.playlists[row], self.locked).menu();
        let asked = row_menu_on(ui, &area, cursor, menu);
        let now = cursor.map(|i| self.playlists[i].name.clone());
        ui.local_mut("chosen", || None, |kept| *kept = now);
        let chosen = asked.and_then(|event| Some(self.of(cursor?, CardEvent::Menu(event))));
        let opened = table.activated().filter(|_| !in_menu);
        chosen.or_else(|| Some(self.of(opened?, CardEvent::Open)))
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

/// What people call `source`, a name as `musicctl` has it.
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
