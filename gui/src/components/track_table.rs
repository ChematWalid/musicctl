//! Tracks in rows that can be selected, played and, in a playlist, dragged.

use std::collections::BTreeSet;

use cpui::{Align, IconName, Response, TableColumn, Ui};

use crate::state::library::Track;
use crate::text::{clock, count_tracks};
use crate::theme::size;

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
}

/// What the user did to the table.
pub struct TrackTableEvents {
    /// The selection changed.
    pub selected: bool,
    /// This row was double-clicked, or Enter was pressed on it.
    pub activated: Option<usize>,
    /// The entries at these positions (from 1) were dropped before this row (from 0).
    pub moved: Option<(Vec<usize>, usize)>,
    /// For a context menu.
    pub response: Response,
}

/// Dragged rows of a playlist: their positions, from 1.
struct Rows(Vec<usize>);

impl TrackTable<'_> {
    pub fn show(&self, ui: &mut Ui<'_>, selection: &mut BTreeSet<usize>) -> TrackTableEvents {
        let tracks = self.tracks;
        let before = selection.clone();
        // Cells that take drops also take clicks, so that a click would not select their row.
        let droppable = self.sortable && ui.is_dragging();
        let mut dropped = None;
        let columns = self.columns();
        let table = ui.table(&columns, tracks.len()).selection(selection).h_fill().show(|row, i| {
            let track = &tracks[i];
            if self.sortable {
                row.cell(|ui| grip(ui, tracks, &before, i));
            }
            if self.numbered {
                let pinned = if track.pinned { "• " } else { "" };
                row.text(format_args!("{pinned}{}", track.index)).muted();
            }
            for (text, muted) in [(&track.title, false), (&track.artist, false), (&track.line, true)] {
                if muted && !self.lyrics {
                    continue;
                }
                if !droppable {
                    let cell = row.text(text).truncate();
                    if muted {
                        cell.muted();
                    }
                    continue;
                }
                row.cell(|ui| {
                    if let Some(drop) = drop_cell(ui, text, i) {
                        dropped = Some(drop);
                    }
                });
            }
            row.text(clock(f64::from(track.duration))).muted();
        });
        if self.sortable {
            ui.drag_preview(|ui| {
                let count = ui.drag_payload::<Rows>().map_or(0, |rows| rows.0.len());
                ui.text(format_args!("Move {}", count_tracks(count)));
            });
        }
        let input = ui.input();
        let menu = self.menu_open && !input.pressed && !input.secondary;
        if menu {
            *selection = before;
        }
        TrackTableEvents {
            selected: table.changed() && !menu,
            activated: table.activated().filter(|_| !menu),
            moved: dropped.map(|(Rows(positions), gap)| (positions, gap)),
            response: table.response(),
        }
    }

    fn columns(&self) -> Vec<TableColumn<'static>> {
        let mut columns = Vec::new();
        if self.sortable {
            columns.push(TableColumn::new("").w(size::COLUMN_GRIP));
        }
        if self.numbered {
            columns.push(TableColumn::new("#").w(size::COLUMN_INDEX).align(Align::End));
        }
        columns.extend([TableColumn::new("Title").w_fill(), TableColumn::new("Artist").w_fill()]);
        if self.lyrics {
            columns.push(TableColumn::new("Lyrics").w_fill());
        }
        columns.push(TableColumn::new("Length").w(size::COLUMN_LENGTH).align(Align::End));
        columns
    }
}

/// The handle that drags row `i`, with the others if it is one of the selected.
fn grip(ui: &mut Ui<'_>, tracks: &[Track], selection: &BTreeSet<usize>, i: usize) {
    let grip = ui.button(format_args!("Drag {}", tracks[i].title)).icon(IconName::GripVertical);
    let grip = grip.icon_only().ghost().small().tooltip("Drag to move").response();
    ui.drag_source(&grip, || {
        let rows = if selection.contains(&i) { selection } else { &[i].into() };
        Rows(rows.iter().map(|&row| tracks[row].index).collect())
    });
}

/// Text that dragged rows can be dropped on; returns them and the gap they go to.
fn drop_cell(ui: &mut Ui<'_>, text: &str, row: usize) -> Option<(Rows, usize)> {
    // The target needs the cell's response, which its contents depend on: use the last frame's.
    let side = ui.local("side", || None::<bool>);
    let accent = ui.theme().accent;
    let ((), cell) = ui.stack().fill().children_with_response(|ui| {
        ui.row().fill().items_center().children(|ui| {
            ui.text(text).truncate();
        });
        if let Some(after) = side {
            ui.column().fill().when(after, |c| c.justify_end()).children(|ui| {
                ui.column().w_fill().h(size::DROP_LINE).bg(accent).children(|_| {});
            });
        }
    });
    let mut target = ui.drop_target::<Rows>(&cell);
    let after = target.pointer_relative().map(|(_, y)| y > 0.5);
    let dropped = target.drop();
    if after != side {
        ui.local_mut("side", || None, |side| *side = after);
        ui.request_repaint();
    }
    Some((dropped?, row + usize::from(after.or(side).unwrap_or(false))))
}
