//! Rows of a table that are dragged to another place in it.

use std::collections::BTreeSet;

use cpui::{IconName, Theme, Ui};

use crate::state::library::Track;
use crate::theme::size;

/// Dragged rows of a playlist: their positions, from 1.
pub struct Rows(pub Vec<usize>);

/// Whether rows are dragged now, or were in the last pass: in the frame of the drop the drag is over
/// already, but the cells that take it must still be there.
pub fn is_dragging(ui: &mut Ui<'_>) -> bool {
    let dragging = ui.is_dragging();
    ui.local_mut("dragging", || false, |before| std::mem::replace(before, dragging)) || dragging
}

/// The row that is dragged from now on: the pointer was pressed on it and then moved. `row` is the one under the
/// pointer. True once for each press.
pub fn drag_started(ui: &mut Ui<'_>, row: Option<usize>) -> Option<usize> {
    let input = ui.input();
    let (pressed, down, pointer) = (input.pressed, input.down && !input.touch, input.pointer);
    ui.local_mut(
        "pressed at",
        || None::<(usize, (f32, f32))>,
        |start| {
            if pressed {
                *start = row.zip(pointer);
            }
            let far =
                |(x, y): (f32, f32), (to_x, to_y): (f32, f32)| (to_x - x).hypot(to_y - y) > size::DRAG_FROM;
            let dragged = start.zip(pointer).filter(|((_, from), to)| down && far(*from, *to));
            if dragged.is_some() || !down {
                *start = None;
            }
            dragged.map(|((row, _), _)| row)
        },
    )
}

/// The handle that drags row `i`, with the others if it is one of the selected.
pub fn grip(ui: &mut Ui<'_>, tracks: &[Track], selection: &BTreeSet<usize>, i: usize, lit: bool) {
    handle(ui, &tracks[i].title, lit, || {
        let rows = if selection.contains(&i) { selection } else { &[i].into() };
        Rows(rows.iter().map(|&row| tracks[row].index).collect())
    });
}

/// The handle of a row that is about the song `title` and `carries` this. It is quiet unless it is `lit`. Only the
/// pointer can use it, so Tab goes past it: keys and the menu move songs too.
pub fn handle<T: 'static>(ui: &mut Ui<'_>, title: &str, lit: bool, carries: impl FnOnce() -> T) {
    let t = ui.theme();
    let quiet = Theme { foreground: t.muted_foreground, ..t };
    ui.with_theme(if lit { t } else { quiet }, |ui| {
        let grip = ui.button(format_args!("Drag {title}")).icon(IconName::GripVertical);
        let grip = grip.icon_only().ghost().small().tab_stop(false).tooltip("Drag to move").response();
        ui.drag_source(&grip, carries);
    });
}

/// `content` that dragged rows can be dropped on; returns them and the gap they go to.
///
/// The target needs the cell's response, which its contents depend on, so the side is that of the last frame.
pub fn drop_cell<T: 'static>(
    ui: &mut Ui<'_>,
    row: usize,
    content: impl FnOnce(&mut Ui<'_>),
) -> Option<(T, usize)> {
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
    let mut target = ui.drop_target::<T>(&cell);
    let after = target.pointer_relative().map(|(_, y)| y > 0.5);
    let dropped = target.drop();
    if after != side {
        ui.local_mut("side", || None, |side| *side = after);
        ui.request_repaint();
    }
    Some((dropped?, row + usize::from(after.or(side).unwrap_or(false))))
}
