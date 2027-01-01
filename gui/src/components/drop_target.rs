//! Where dragged songs can be let go.

use cpui::{Rect, Response, Ui};

use super::bare_table::{gap_top, nearest_gap, row_at};
use crate::state::dragging::{Dragged, Says};
use crate::theme::size;

/// Whether `area` has what is `dragged` under the pointer now.
pub fn is_over(ui: &Ui<'_>, dragged: Option<&Dragged>, area: Rect) -> bool {
    dragged.is_some() && ui.input().pointer.is_some_and(|(x, y)| area.contains(x, y))
}

/// Lets songs be dropped on `area`; `says` what that does or why it cannot be, or `None` where nothing happens.
/// Returns whether they were dropped. The window shows what it says, and lights the area up.
pub fn drop_target(
    ui: &Ui<'_>,
    dragged: Option<&Dragged>,
    area: Rect,
    says: impl FnOnce(&Dragged) -> Option<Says>,
) -> bool {
    let Some(dragged) = dragged.filter(|_| is_over(ui, dragged, area)) else { return false };
    let Some(says) = says(dragged) else { return false };
    let dropped = says.is_ok() && ui.input().released;
    dragged.enter(area, says);
    dropped
}

/// Lets a dragged `T` be dropped between the `count` rows of a [`bare`](super::bare_table::bare) `table`, wherever the
/// pointer is on it; returns it and the gap it goes to. It is called where the table is drawn, directly after it.
///
/// `takes` is asked with the row under the pointer, if there is one, and the gap nearest to the pointer. It tells the gap
/// that the drop goes to, which a line shows, or `None` where nothing can be dropped.
pub fn drop_between<T: 'static>(
    ui: &mut Ui<'_>,
    table: &Response,
    count: usize,
    takes: impl FnOnce(Option<usize>, usize) -> Option<usize>,
) -> Option<(T, usize)> {
    let mut target = ui.drop_target::<T>(table);
    if !target.hovered() {
        return None;
    }
    let dropped = target.drop();
    let gap = takes(row_at(ui, table, count), nearest_gap(ui, table, count)?)?;
    if dropped.is_none() {
        let (top, accent) = (gap_top(ui, table, gap, size::DROP_LINE), ui.theme().accent);
        let line = ui.column().absolute().top(top).left(0).right(0).h(size::DROP_LINE);
        line.bg(accent).children(|_| {});
    }
    Some((dropped?, gap))
}
