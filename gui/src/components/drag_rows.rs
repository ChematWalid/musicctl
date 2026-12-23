//! Rows of a table that are dragged to another place in it.

use std::collections::BTreeSet;

use cpui::{IconName, Response, Ui};

use crate::state::library::Track;
use crate::text::count_tracks;
use crate::theme::size;

/// Dragged rows of a playlist: their positions, from 1.
pub struct Rows(pub Vec<usize>);

/// Whether rows are dragged now, or were in the last pass: in the frame of the drop the drag is over
/// already, but the cells that take it must still be there.
pub fn is_dragging(ui: &mut Ui<'_>) -> bool {
    let dragging = ui.is_dragging();
    ui.local_mut("dragging", || false, |before| std::mem::replace(before, dragging)) || dragging
}

/// Whether the pointer was pressed on `table` and then moved as for a drag. True once for each press.
pub fn is_drag_tried(ui: &mut Ui<'_>, table: &Response) -> bool {
    let input = ui.input();
    let (pressed, down, pointer) = (input.pressed, input.down && !input.touch, input.pointer);
    let on_table = table.hovered();
    ui.local_mut(
        "pressed at",
        || None::<(f32, f32)>,
        |start| {
            if pressed {
                *start = pointer.filter(|_| on_table);
            }
            let far =
                |(x, y): (f32, f32), (to_x, to_y): (f32, f32)| (to_x - x).hypot(to_y - y) > size::DRAG_FROM;
            let tried = down && start.zip(pointer).is_some_and(|(from, to)| far(from, to));
            if tried || !down {
                *start = None;
            }
            tried
        },
    )
}

/// What is under the pointer while rows are dragged.
pub fn drag_preview(ui: &mut Ui<'_>) {
    ui.drag_preview(|ui| {
        let count = ui.drag_payload::<Rows>().map_or(0, |rows| rows.0.len());
        ui.text(format_args!("Move {}", count_tracks(count)));
    });
}

/// The handle that drags row `i`, with the others if it is one of the selected.
pub fn grip(ui: &mut Ui<'_>, tracks: &[Track], selection: &BTreeSet<usize>, i: usize) {
    let grip = ui.button(format_args!("Drag {}", tracks[i].title)).icon(IconName::GripVertical);
    let grip = grip.icon_only().ghost().small().tooltip("Drag to move").response();
    ui.drag_source(&grip, || {
        let rows = if selection.contains(&i) { selection } else { &[i].into() };
        Rows(rows.iter().map(|&row| tracks[row].index).collect())
    });
}

/// `content` that dragged rows can be dropped on; returns them and the gap they go to.
pub fn drop_cell(ui: &mut Ui<'_>, row: usize, content: impl FnOnce(&mut Ui<'_>)) -> Option<(Rows, usize)> {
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
