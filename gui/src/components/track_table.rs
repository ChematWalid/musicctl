//! Tracks in rows that can be selected, played and, in a playlist, dragged.

use std::collections::BTreeSet;

use cpui::{Align, IconName, Response, TableColumn, Theme, Ui};

use super::cover::cover_with;
use super::playing_mark::playing_mark;
use super::song_names::title_and_artist;
use crate::state::covers::Art;
use crate::state::library::Track;
use crate::text::{clock, count_tracks};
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
}

/// What the user did to the table.
pub struct TrackTableEvents {
    /// The selection changed.
    pub selected: bool,
    /// This row was double-clicked, Enter was pressed on it, or the play button on its cover.
    pub activated: Option<usize>,
    /// The entries at these positions (from 1) were dropped before this row (from 0).
    pub moved: Option<(Vec<usize>, usize)>,
    /// For a context menu.
    pub response: Response,
}

/// Dragged rows of a list: their positions, from 1.
pub(super) struct Rows(pub Vec<usize>);

impl TrackTable<'_> {
    /// `current` is the file that is in the player, and whether it plays now. `art` tells the cover
    /// of a file; it is asked only for rows on screen, or near it.
    pub fn show(
        &self,
        ui: &mut Ui<'_>,
        selection: &mut BTreeSet<usize>,
        current: Option<(&str, bool)>,
        mut art: impl FnMut(&Ui<'_>, &str) -> Art,
    ) -> TrackTableEvents {
        let tracks = self.tracks;
        let before = selection.clone();
        // Cells that take drops also take clicks, so that a click would not select their row.
        // In the frame of the drop the drag is over already, but its cells must still be there.
        let dragging = ui.is_dragging();
        let dragged = ui.local_mut("dragging", || false, |before| std::mem::replace(before, dragging));
        let droppable = self.sortable && (dragging || dragged);
        let (mut dropped, mut played, mut on_button) = (None, None, None);
        let columns = self.columns();
        // The row under the pointer is known only after the table: use the last frame's.
        let hovered = ui.local("hovered", || None::<usize>);
        let table = bare(ui, |ui| {
            let table = ui.table(&columns, tracks.len()).row_height(size::TRACK_ROW);
            table.selection(selection).h_fill().show(|row, i| {
                let track = &tracks[i];
                let current = current.filter(|(file, _)| *file == track.file);
                if self.sortable {
                    row.cell(|ui| {
                        let t = ui.theme();
                        let quiet = Theme { foreground: t.border_strong, ..t };
                        let shown = if hovered == Some(i) { t } else { quiet };
                        ui.with_theme(shown, |ui| {
                            let handle = |ui: &mut Ui<'_>| grip(ui, tracks, &before, i);
                            if !droppable {
                                handle(ui);
                            } else if let Some(drop) = drop_cell(ui, i, handle) {
                                dropped = Some(drop);
                            }
                        });
                    });
                }
                if self.numbered {
                    let pinned = if track.pinned { "• " } else { "" };
                    row.text(format_args!("{pinned}{}", track.index)).muted().text_sm().tabular_nums(true);
                }
                row.cell(|ui| {
                    let mut names = |ui: &mut Ui<'_>| {
                        ui.row().fill().gap(space::MEDIUM).items_center().children(|ui| {
                            let art = art(ui, &track.file);
                            cover_with(ui, &art, &track.file, size::COVER_ROW, "", |ui| {
                                // For the keyboard, where the arrows select one row.
                                let only = current.is_none() && before.iter().eq([&i]);
                                if (hovered == Some(i) || only) && !droppable {
                                    // The same button before and after its cover is loaded.
                                    let play = ui.key("play", |ui| play_button(ui, &track.title));
                                    played = play.clicked().then_some(i).or(played);
                                    on_button = play.hovered().then_some(i).or(on_button);
                                } else if let Some((_, playing)) = current {
                                    playing_mark(ui, size::COVER_ROW, playing);
                                }
                            });
                            title_and_artist(ui, &track.title, &track.artist, current.is_some());
                        });
                    };
                    if !droppable {
                        names(ui);
                    } else if let Some(drop) = drop_cell(ui, i, names) {
                        dropped = Some(drop);
                    }
                });
                if self.lyrics {
                    row.text(&track.line).muted().truncate();
                }
                // A playlist that a rule filled does not know the lengths.
                let length = (track.duration > 0).then(|| clock(f64::from(track.duration)));
                row.text(length.unwrap_or_default()).muted().tabular_nums(true);
            })
        });
        // A row is not hovered while its button is: the button would go away under the pointer.
        let now_hovered = on_button.or(table.hovered());
        if now_hovered != hovered {
            ui.local_mut("hovered", || None, |kept| *kept = now_hovered);
            ui.request_repaint();
        }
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
            activated: table.activated().filter(|_| !menu).or(played),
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
        columns.push(TableColumn::new("Title").w_fill());
        if self.lyrics {
            columns.push(TableColumn::new("Lyrics").w_fill());
        }
        columns.push(TableColumn::new("Length").w(size::COLUMN_LENGTH).align(Align::End));
        columns
    }
}

/// Draws a table whose covers make the rows: without a frame and lines, as CPUI has no option
/// for that, its covers in line with what is above it, and its header, which is as high as a row and
/// says nothing new, above what is visible.
pub fn bare<R>(ui: &mut Ui<'_>, table: impl FnOnce(&mut Ui<'_>) -> R) -> R {
    let t = ui.theme();
    let plain = Theme { border: t.border.alpha(0.0), ..t };
    let out = -space::MEDIUM;
    ui.stack().fill().children(|ui| {
        let window = ui.stack().absolute().top(0).bottom(0).left(out).right(out).overflow_hidden();
        window.children(|ui| {
            let all = ui.column().absolute().top(-size::TRACK_ROW).bottom(0).left(0).right(0);
            all.children(|ui| ui.with_theme(plain, table))
        })
    })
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

/// The handle that drags row `i`, with the others if it is one of the selected.
fn grip(ui: &mut Ui<'_>, tracks: &[Track], selection: &BTreeSet<usize>, i: usize) {
    let grip = ui.button(format_args!("Drag {}", tracks[i].title)).icon(IconName::GripVertical);
    let grip = grip.icon_only().ghost().small().tooltip("Drag to move").response();
    ui.drag_source(&grip, || {
        let rows = if selection.contains(&i) { selection } else { &[i].into() };
        Rows(rows.iter().map(|&row| tracks[row].index).collect())
    });
}

/// `content` that dragged rows can be dropped on; returns them and the gap they go to.
pub(super) fn drop_cell(
    ui: &mut Ui<'_>,
    row: usize,
    content: impl FnOnce(&mut Ui<'_>),
) -> Option<(Rows, usize)> {
    // The target needs the cell's response, which its contents depend on: use the last frame's.
    let side = ui.local("side", || None::<bool>);
    let accent = ui.theme().accent;
    let ((), cell) = ui.stack().fill().children_with_response(|ui| {
        content(ui);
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
