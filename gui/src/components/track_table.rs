//! Tracks in rows that can be selected, played and, in a playlist, dragged.

use std::collections::BTreeSet;

use cpui::{Rect, Response, TableResponse, TableRow, Theme, Ui};

use super::bare_table::{bare, row_place};
use super::column_names::column_names;
use super::cover::cover_with;
use super::cover_button::play_button;
use super::drag_rows::{Rows, drag_started, drop_cell, grip, is_dragging};
use super::like_button::LikeButton;
use super::link_text::{Look, Words, album_words, artist_words, link_text};
use super::menus::Spot;
use super::menus::rows::choose_row;
use super::playing_mark::playing_mark;
use super::row_hover::RowHover;
use super::song_names::title_and_artists;
use super::track_columns::{Cell, Column, columns};
use crate::nav::Command;
use crate::state::covers::Art;
use crate::state::library::{Source, Track};
use crate::state::likes::Likes;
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
    /// Rows can be dragged to another place.
    pub sortable: bool,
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
    /// The entries at these positions (from 1) were dropped before this row (from 0).
    pub moved: Option<(Vec<usize>, usize)>,
    /// These rows are dragged from now on.
    pub dragged: Option<BTreeSet<usize>>,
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
    /// Cells take drops only then: such a cell also takes clicks, which would not select its row.
    droppable: bool,
    dropped: Option<(Rows, usize)>,
    played: Option<usize>,
    opened: Option<Source>,
    likes: Option<&'a Likes>,
    liked: Option<(usize, bool)>,
}

impl TrackTable<'_> {
    /// `current` is the file that is in the player, and whether it plays now. `art` tells the cover
    /// of a file; it is asked only for rows on screen, or near it.
    /// All that are selected are dragged, or the one under the pointer.
    pub fn show(
        &self,
        ui: &mut Ui<'_>,
        selection: &mut BTreeSet<usize>,
        cursor: &mut Option<usize>,
        current: Option<(&str, bool)>,
        mut art: impl FnMut(&Ui<'_>, &str) -> Art,
    ) -> TrackTableEvents {
        let before = selection.clone();
        let shown = columns(self);
        let declared: Vec<_> = shown.iter().map(|column| column.name.declare(&ui.theme())).collect();
        let height = track_row(&ui.theme());
        let mut rowing = Rowing::new(ui, self, &before, current);
        let mut rows = |ui: &mut Ui<'_>| {
            let table = ui.table(&declared, self.tracks.len()).row_height(height);
            table.selection(selection).selected(cursor).h_fill().show(|row, i| {
                rowing.cells(row, i, &shown, (self.sortable, &mut art));
            })
        };
        let (sorted, table) = ui.column().fill().children(|ui| (self.names(ui, &shown), bare(ui, &mut rows)));
        rowing.hover.keep(ui, &table);
        let started = drag_started(ui, rowing.hover.now(&table)).filter(|_| !self.menu_open);
        let dragged = started.map(|row| if before.contains(&row) { before.clone() } else { [row].into() });
        let Rowing { dropped, played, opened, liked, .. } = rowing;
        let moved = dropped.map(|(Rows(positions), gap)| (positions, gap));
        let (selected, activated, place) = self.settle(ui, &table, (selection, cursor), &before);
        let response = table.response();
        let activated = activated.or(played);
        TrackTableEvents { selected, sorted, activated, opened, liked, moved, dragged, place, response }
    }

    /// Selects what a menu is asked for, and leaves the selection as it was `before` while one is open. Returns
    /// whether it changed, the row that was activated, and where a menu opens.
    fn settle(
        &self,
        ui: &Ui<'_>,
        table: &TableResponse,
        (selection, cursor): (&mut BTreeSet<usize>, &mut Option<usize>),
        before: &BTreeSet<usize>,
    ) -> (bool, Option<usize>, Rect) {
        let area = table.response();
        choose_row(ui, &area, self.tracks.len(), (selection, cursor));
        if area.focused()
            && ui.action(Command::Mark)
            && let Some(row) = *cursor
            && !selection.remove(&row)
        {
            selection.insert(row);
        }
        let menu = self.is_for_menu(ui);
        if menu {
            selection.clone_from(before);
        }
        let place = row_place(ui, &area, cursor.or(selection.first().copied()).unwrap_or_default());
        (table.changed() && !menu, table.activated().filter(|_| !menu), place)
    }

    /// The names of the columns, where there is room. Returns the one that was clicked.
    fn names(&self, ui: &mut Ui<'_>, shown: &[&Column]) -> Option<SortKey> {
        let order = self.order.filter(|_| self.has_room(size::COLUMNS_FROM))?;
        column_names(ui, shown.iter().map(|column| column.name), order)
    }

    /// Whether what the table takes for a selection was meant for the menu over it.
    fn is_for_menu(&self, ui: &Ui<'_>) -> bool {
        let input = ui.input();
        self.menu_open && !input.pressed && !input.secondary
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
            droppable: table.sortable && is_dragging(ui),
            dropped: None,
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
        let t = ui.theme();
        let quiet = Theme { foreground: t.border_strong, ..t };
        let shown = if self.hover.is_on(i) { t } else { quiet };
        let (tracks, selection) = (self.tracks, self.selection);
        ui.with_theme(shown, |ui| self.droppable(ui, i, |_, ui| grip(ui, tracks, selection, i)));
    }

    /// Cover, title and artist of row `i`.
    fn song(&mut self, ui: &mut Ui<'_>, i: usize, art: &mut impl FnMut(&Ui<'_>, &str) -> Art) {
        let track = &self.tracks[i];
        let current = self.current.filter(|(file, _)| *file == track.file);
        self.droppable(ui, i, |this, ui| {
            ui.row().fill().gap(space::MEDIUM).items_center().children(|ui| {
                let art = art(ui, &track.file);
                cover_with(ui, &art, &track.file, size::COVER_ROW, "", |ui| {
                    this.on_cover(ui, i, current.map(|(_, playing)| playing));
                });
                let artists = credits(track);
                let look = Look::small(ui).in_row();
                let (opened, area) = title_and_artists(ui, &track.title, &artists, look, current.is_some());
                this.on_link(i, opened, area);
            });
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
        let button = LikeButton { liked, adds: false, key: None, tab_stop: false };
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
        if (self.hover.is_on(i) || only) && !self.droppable {
            let play = ui.key("play", |ui| play_button(ui, &self.tracks[i].title));
            self.played = play.clicked().then_some(i).or(self.played);
            self.hover.note_button(i, &play);
        } else if let Some(playing) = playing {
            playing_mark(ui, size::COVER_ROW, playing);
        }
    }

    /// Draws `content` in a cell of row `i`, which takes dragged rows while there are some.
    fn droppable(&mut self, ui: &mut Ui<'_>, i: usize, content: impl FnOnce(&mut Self, &mut Ui<'_>)) {
        if !self.droppable {
            content(self, ui);
        } else if let Some(drop) = drop_cell(ui, i, |ui| content(self, ui)) {
            self.dropped = Some(drop);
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
