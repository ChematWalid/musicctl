//! Where what is dragged can be let go.

use cpui::{Rect, Response, Ui};

use super::bare_table::{gap_top, nearest_gap};
use crate::state::dragging::{Deed, Dragged, DropTarget};
use crate::theme::size;

/// Whether `area` has what is `dragged` under the pointer now.
pub fn is_over(ui: &Ui<'_>, dragged: Option<&Dragged>, area: Rect) -> bool {
    dragged.is_some() && ui.input().pointer.is_some_and(|(x, y)| area.contains(x, y))
}

/// Lets what is `dragged` be dropped on `area`, which stands for `to`. Returns what to do once it was. The window shows
/// what that says, and lights the area up.
pub fn drop_on(ui: &Ui<'_>, dragged: Option<&Dragged>, area: Rect, to: &impl DropTarget) -> Option<Deed> {
    let dragged = dragged.filter(|_| is_over(ui, dragged, area))?;
    let says = to.takes(dragged)?;
    let deed = says.as_ref().ok().filter(|_| ui.input().released).map(|offer| offer.deed.clone());
    dragged.enter(area, says);
    deed
}

/// Lets a dragged `T` be dropped between the `count` rows of a [`bare`](super::bare_table::bare) `table`, wherever the
/// pointer is on it; returns it and the gap it goes to. It is called where the table is drawn, directly after it.
///
/// `takes` tells the gap that the drop goes to, which a line shows, for the one nearest to the pointer.
pub fn drop_between<T: 'static>(
    ui: &mut Ui<'_>,
    table: &Response,
    count: usize,
    takes: impl FnOnce(usize) -> usize,
) -> Option<(T, usize)> {
    let mut target = ui.drop_target::<T>(table);
    if !target.hovered() {
        return None;
    }
    let dropped = target.drop();
    let gap = takes(nearest_gap(ui, table, count)?);
    if dropped.is_none() {
        let (top, accent) = (gap_top(ui, table, gap, size::DROP_LINE), ui.theme().accent);
        let line = ui.column().absolute().top(top).left(0).right(0).h(size::DROP_LINE);
        line.bg(accent).children(|_| {});
    }
    Some((dropped?, gap))
}
