//! Rows of a table that are dragged to another place in it.

use std::collections::BTreeSet;

use cpui::{IconName, Theme, Ui};

use crate::state::library::Track;
use crate::theme::size;

/// Dragged rows of a playlist: their positions, from 1.
pub struct Rows(pub Vec<usize>);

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
