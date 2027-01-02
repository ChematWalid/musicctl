//! Tracks in rows that can be selected, played and, in a playlist, dragged.

use std::collections::BTreeSet;

use cpui::{Rect, Response, TableRow, Ui};

use super::bare_table::{bare, row_place};
use super::column_names::column_names;
use super::cover::cover_with;
use super::cover_button::play_button;
use super::draggable::{drag_started, grip};
use super::drop_target::drop_between;
use super::like_button::LikeButton;
use super::link_text::{Look, Words, album_words, artist_words, link_text};
use super::menus::Spot;
use super::menus::rows::{is_for_menu, select_rows};
use super::playing_mark::playing_mark;
use super::row_hover::RowHover;
use super::song_names::title_and_artists;
use super::track_columns::{Cell, Column, columns};
use crate::state::browse::SongOrder;
use crate::state::covers::Art;
use crate::state::dragging::{Deed, Dragged};
use crate::state::library::{Source, Track};
use crate::state::likes::Likes;
use crate::state::selection::Selection;
use crate::state::sorting::{Order, SortKey};
use crate::theme::{size, space, track_row};

pub struct TrackTable<'a> {
    pub tracks: &'a [Track],
    /// Shows the positions in the playlist, and which tracks are pinned.
    pub numbered: bool,
    /// Shows the lyric line that a search matched.
    pub lyrics: bool,
    /// Has a column with their hearts.
    pub likes: Option<&'a Likes>,
    /// The order that the songs have and can get, for which each has a handle.
    pub place: Option<&'a SongOrder>,
    pub dragged: Option<&'a Dragged>,
    /// Keeps the selection: the table also gets the keys of a menu that is open over it.
    pub menu_open: bool,
    /// How the songs are sorted, which the names of the columns show and change; `None` has no names
    /// and only the most important columns.
    pub order: Option<Order>,
    /// The width of the window without what is beside the table: it decides which columns there are.
    pub width: f32,
}

/// What the user did to the table.
pub struct TrackTableEvents {
    /// The selection changed.
    pub selected: bool,
    /// This row was double-clicked, Enter was pressed on it, or the play button on its cover.
    pub activated: Option<usize>,
    /// The page of this artist or album was asked for.
    pub opened: Option<Source>,
    /// The heart of this row was used: to like it, or no longer.
    pub liked: Option<(usize, bool)>,
    /// The name of the column with this was clicked.
    pub sorted: Option<SortKey>,
    /// What was dragged was dropped between the songs.
    pub dropped: Option<Deed>,
    /// This row is dragged from now on.
    pub dragged: Option<usize>,
    /// All of it.
    pub response: Response,
    /// The row that a menu for the selected songs is about, where the keyboard opens it.
    pub place: Rect,
}

impl TrackTableEvents {
    /// Where the menu of the selected songs opens.
    pub fn spot(&self) -> Spot<'_> {
        Spot { target: &self.response, keys: &self.response, place: self.place }
    }
}

/// What the cells of all rows need, and what was done in them.
struct Rowing<'a> {
    tracks: &'a [Track],
    /// The selection before this pass.
    selection: &'a BTreeSet<usize>,
    current: Option<(&'a str, bool)>,
    hover: RowHover,
    /// Something is dragged now: covers show no button then.
    dragging: bool,
    /// The row whose handle a finger rests on.
    held: Option<usize>,
    played: Option<usize>,
    opened: Option<Source>,
    likes: Option<&'a Likes>,
    liked: Option<(usize, bool)>,
}

impl TrackTable<'_> {
    /// `current` is the file that is in the player, and whether it plays now. `art` tells the cover
    /// of a file; it is asked only for rows on screen, or near it.
    pub fn show(
        &self,
        ui: &mut Ui<'_>,
        selection: &mut Selection,
        current: Option<(&str, bool)>,
        mut art: impl FnMut(&Ui<'_>, &str) -> Art,
    ) -> TrackTableEvents {
        let (before, height) = (selection.clone(), track_row(&ui.theme()));
        let shown = columns(self);
        let declared: Vec<_> = shown.iter().map(|column| column.name.declare(&ui.theme())).collect();
        let mut rowing = Rowing::new(ui, self, &before, current);
        let (mut dropped, sortable) = (None, self.place.is_some_and(SongOrder::can_change));
        let Selection { rows: selected, cursor, .. } = &mut *selection;
        let mut rows = |ui: &mut Ui<'_>| {
            let table = ui.table(&declared, self.tracks.len()).row_height(height);
            let table = table.selection(selected).selected(cursor).h_fill().show(|row, i| {
                rowing.cells(row, i, &shown, (sortable, &mut art));
            });
            if let Some(order) = self.place {
                dropped = drop_between(ui, self.dragged, &table.response(), self.tracks.len(), order);
            }
            table
        };
        let (sorted, table) = ui.column().fill().children(|ui| (self.names(ui, &shown), bare(ui, &mut rows)));
        rowing.hover.keep(ui, &table);
        let started = drag_started(ui, rowing.hover.now(&table)).filter(|_| !self.menu_open);
        let Rowing { played, opened, liked, held, .. } = rowing;
        let dragged = started.or(held);
        let selected = select_rows(ui, &table, self.tracks, (selection, &before), self.menu_open);
        let response = table.response();
        let row = selection.cursor.or(selection.first().copied()).unwrap_or_default();
        let place = row_place(ui, &response, row);
        let activated = table.activated().filter(|_| !is_for_menu(ui, self.menu_open)).or(played);
        TrackTableEvents { selected, sorted, activated, opened, liked, dropped, dragged, place, response }
    }

    /// The names of the columns, where there is room. Returns the one that was clicked.
    fn names(&self, ui: &mut Ui<'_>, shown: &[&Column]) -> Option<SortKey> {
        let order = self.order.filter(|_| self.has_room(size::COLUMNS_FROM))?;
        column_names(ui, shown.iter().map(|column| column.name), order)
    }

    /// Whether it is a list with an order, in a window that is at least `width` wide.
    pub fn has_room(&self, width: f32) -> bool {
        self.order.is_some() && self.width >= width
    }
}

impl<'a> Rowing<'a> {
    fn new(
        ui: &mut Ui<'_>,
        table: &TrackTable<'a>,
        selection: &'a BTreeSet<usize>,
        current: Option<(&'a str, bool)>,
    ) -> Self {
        Rowing {
            tracks: table.tracks,
            selection,
            current,
            hover: RowHover::new(ui),
            dragging: table.dragged.is_some(),
            held: None,
            played: None,
            opened: None,
            likes: table.likes,
            liked: None,
        }
    }

    /// Row `i` with the columns `shown`. A row that is not `sortable` has no handle.
    fn cells(
        &mut self,
        row: &mut TableRow<'_, '_>,
        i: usize,
        shown: &[&Column],
        (sortable, art): (bool, &mut impl FnMut(&Ui<'_>, &str) -> Art),
    ) {
        for column in shown {
            row.cell(|ui| match column.cell {
                Cell::Grip if sortable => self.grip(ui, i),
                Cell::Grip => {}
                Cell::Song => self.song(ui, i, art),
                Cell::Like => self.heart(ui, i),
                Cell::Album => self.album(ui, i),
                Cell::Plain(cell) => cell(ui, &self.tracks[i]),
            });
        }
    }

    /// The handle of row `i`, which is quiet until the pointer is on the row.
    fn grip(&mut self, ui: &mut Ui<'_>, i: usize) {
        let used = grip(ui, &self.tracks[i].title, self.hover.is_on(i));
        self.hover.note(i, used.hovered);
        self.held = used.held.then_some(i).or(self.held);
    }

    /// Cover, title and artist of row `i`.
    fn song(&mut self, ui: &mut Ui<'_>, i: usize, art: &mut impl FnMut(&Ui<'_>, &str) -> Art) {
        let track = &self.tracks[i];
        let current = self.current.filter(|(file, _)| *file == track.file);
        ui.row().fill().gap(space::MEDIUM).items_center().children(|ui| {
            let art = art(ui, &track.file);
            cover_with(ui, &art, &track.file, size::COVER_ROW, "", |ui| {
                self.on_cover(ui, i, current.map(|(_, playing)| playing));
            });
            let artists = credits(track);
            let look = Look::small(ui).in_row();
            let (opened, area) = title_and_artists(ui, &track.title, &artists, look, current.is_some());
            self.on_link(i, opened, area);
        });
    }

    fn album(&mut self, ui: &mut Ui<'_>, i: usize) {
        let track = &self.tracks[i];
        let look = Look::quiet(ui).in_row();
        ui.column().w_fill().items_start().children(|ui| {
            let (opened, area) = link_text(ui, &album_words(&track.album, &track.album_artist), look);
            self.on_link(i, opened, Some(area));
        });
    }

    /// Always there for a liked song, else for the row that the pointer or the keyboard is on.
    fn heart(&mut self, ui: &mut Ui<'_>, i: usize) {
        let track = &self.tracks[i];
        let Some(likes) = self.likes.filter(|_| !track.missing) else { return };
        let liked = likes.has(&track.file);
        if !(liked || self.hover.is_on(i) || self.selection.iter().eq([&i])) {
            return;
        }
        let button = LikeButton { liked, adds: false, key: None, tab_stop: false, of: &track.title };
        let (used, area) = ui.row().children_with_response(|ui| button.show(ui));
        self.hover.note_button(i, &area);
        if used {
            self.liked = Some((i, !liked));
        }
    }

    fn on_link(&mut self, i: usize, opened: Option<Source>, area: Option<Response>) {
        self.opened = opened.or(self.opened.take());
        if let Some(area) = area {
            self.hover.note_button(i, &area);
        }
    }

    /// The play button, or the mark of the song in the player, which is `playing` or paused.
    ///
    /// For the keyboard, a row also has its button when it is the only one selected: the arrows select one.
    /// The button is the same before and after its cover is loaded.
    fn on_cover(&mut self, ui: &mut Ui<'_>, i: usize, playing: Option<bool>) {
        let only = playing.is_none() && self.selection.iter().eq([&i]);
        if (self.hover.is_on(i) || only) && !self.dragging {
            let play = ui.key("play", |ui| play_button(ui, &self.tracks[i].title));
            self.played = play.clicked().then_some(i).or(self.played);
            self.hover.note_button(i, &play);
        } else if let Some(playing) = playing {
            playing_mark(ui, size::COVER_ROW, playing);
        }
    }
}

/// Its artists, with links if the library has the song.
fn credits(track: &Track) -> Vec<Words> {
    if !track.is_there() {
        return vec![Words::plain(&track.artist)];
    }
    artist_words(&track.artist, &track.artists)
}
