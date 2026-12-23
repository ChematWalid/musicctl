//! Tracks in rows that can be selected, played and, in a playlist, dragged.

use std::collections::BTreeSet;

use cpui::{IconName, Response, TableResponse, TableRow, Theme, Ui};

use super::bare_table::bare;
use super::column_names::column_names;
use super::cover::cover_with;
use super::drag_rows::{Rows, drag_preview, drop_cell, grip, is_drag_tried, is_dragging};
use super::playing_mark::playing_mark;
use super::song_names::title_and_artist;
use super::track_columns::{Cell, Column, columns};
use crate::state::covers::Art;
use crate::state::library::Track;
use crate::state::sorting::{Order, SortKey};
use crate::theme::{COVER_SCRIM, ON_SCRIM, size, space};

pub struct TrackTable<'a> {
    pub tracks: &'a [Track],
    /// Shows the positions in the playlist, and which tracks are pinned.
    pub numbered: bool,
    /// Shows the lyric line that a search matched.
    pub lyrics: bool,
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
    /// The name of the column with this was clicked.
    pub sorted: Option<SortKey>,
    /// The entries at these positions (from 1) were dropped before this row (from 0).
    pub moved: Option<(Vec<usize>, usize)>,
    /// Somebody tried to drag a row that cannot be moved now.
    pub refused: bool,
    /// For a context menu.
    pub response: Response,
}

/// What the cells of all rows need, and what was done in them.
struct Rowing<'a> {
    tracks: &'a [Track],
    /// The selection before this pass.
    selection: &'a BTreeSet<usize>,
    current: Option<(&'a str, bool)>,
    /// The row under the pointer. It is known only after the table: this is the last frame's.
    hovered: Option<usize>,
    /// Cells take drops only then: such a cell also takes clicks, which would not select its row.
    droppable: bool,
    dropped: Option<(Rows, usize)>,
    played: Option<usize>,
    on_button: Option<usize>,
}

impl TrackTable<'_> {
    /// `current` is the file that is in the player, and whether it plays now. `art` tells the cover
    /// of a file; it is asked only for rows on screen, or near it.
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
        let declared: Vec<_> = shown.iter().map(|column| column.declare()).collect();
        let mut rowing = Rowing::new(ui, self, &before, current);
        let mut rows = |ui: &mut Ui<'_>| {
            let table = ui.table(&declared, self.tracks.len()).row_height(size::TRACK_ROW);
            table.selection(selection).selected(cursor).h_fill().show(|row, i| {
                rowing.cells(row, i, &shown, (self.sortable, &mut art));
            })
        };
        let (sorted, table) = ui.column().fill().children(|ui| (self.names(ui, &shown), bare(ui, &mut rows)));
        rowing.keep_hovered(ui, &table);
        if self.sortable {
            drag_preview(ui);
        }
        let Rowing { dropped, played, .. } = rowing;
        let menu = self.is_for_menu(ui);
        if menu {
            *selection = before;
        }
        TrackTableEvents {
            selected: table.changed() && !menu,
            sorted,
            activated: table.activated().filter(|_| !menu).or(played),
            moved: dropped.map(|(Rows(positions), gap)| (positions, gap)),
            refused: !self.sortable && is_drag_tried(ui, &table.response()),
            response: table.response(),
        }
    }

    /// The names of the columns, where there is room. Returns the one that was clicked.
    fn names(&self, ui: &mut Ui<'_>, shown: &[&Column]) -> Option<SortKey> {
        let order = self.order.filter(|_| self.has_room(size::COLUMNS_FROM))?;
        column_names(ui, shown, order)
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
            hovered: ui.local("hovered", || None),
            droppable: table.sortable && is_dragging(ui),
            dropped: None,
            played: None,
            on_button: None,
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
                Cell::Plain(cell) => cell(ui, &self.tracks[i]),
            });
        }
    }

    /// The handle of row `i`, which is quiet until the pointer is on the row.
    fn grip(&mut self, ui: &mut Ui<'_>, i: usize) {
        let t = ui.theme();
        let quiet = Theme { foreground: t.border_strong, ..t };
        let shown = if self.hovered == Some(i) { t } else { quiet };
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
                title_and_artist(ui, &track.title, &track.artist, current.is_some());
            });
        });
    }

    /// The play button, or the mark of the song in the player, which is `playing` or paused.
    fn on_cover(&mut self, ui: &mut Ui<'_>, i: usize, playing: Option<bool>) {
        // For the keyboard, where the arrows select one row.
        let only = playing.is_none() && self.selection.iter().eq([&i]);
        if (self.hovered == Some(i) || only) && !self.droppable {
            // The same button before and after its cover is loaded.
            let play = ui.key("play", |ui| play_button(ui, &self.tracks[i].title));
            self.played = play.clicked().then_some(i).or(self.played);
            self.on_button = play.hovered().then_some(i).or(self.on_button);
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

    /// Notes the row under the pointer for the next frame.
    fn keep_hovered(&self, ui: &mut Ui<'_>, table: &TableResponse) {
        // A row is not hovered while its button is: the button would go away under the pointer.
        let hovered = self.on_button.or(table.hovered());
        if hovered != self.hovered {
            ui.local_mut("hovered", || None, |kept| *kept = hovered);
            ui.request_repaint();
        }
    }
}

/// Covers the cover.
pub(super) fn play_button(ui: &mut Ui<'_>, title: &str) -> Response {
    let t = ui.theme();
    let over = Theme {
        muted: COVER_SCRIM,
        foreground: ON_SCRIM,
        control_height: size::COVER_ROW,
        radius: crate::theme::cover_radius(size::COVER_ROW),
        ..t
    };
    ui.column().size(size::COVER_ROW, size::COVER_ROW).bg(COVER_SCRIM).children(|ui| {
        ui.with_theme(over, |ui| {
            let play = ui.button(format_args!("Play {title}")).icon(IconName::Play);
            play.icon_only().ghost().tab_stop(false).tooltip("Play from here").response()
        })
    })
}
