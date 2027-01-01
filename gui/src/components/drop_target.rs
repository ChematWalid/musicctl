//! Where what is dragged can be let go.

use std::time::Duration;

use cpui::{Rect, Response, Ui};

use super::bare_table::{gap_top, nearest_gap};
use crate::state::dragging::{Deed, Dragged, DropTarget, Says};
use crate::theme::{motion, size};

/// Whether `area` has what is `dragged` under the pointer now.
pub fn is_over(ui: &Ui<'_>, dragged: Option<&Dragged>, area: Rect) -> bool {
    dragged.is_some() && ui.input().pointer.is_some_and(|(x, y)| area.contains(x, y))
}

/// Lets what is `dragged` be dropped on `area`, which stands for `to`. Returns what to do once it was. The window shows
/// what that says, and lights the area up.
pub fn drop_on(ui: &Ui<'_>, dragged: Option<&Dragged>, area: Rect, to: &impl DropTarget) -> Option<Deed> {
    let dragged = dragged.filter(|_| is_over(ui, dragged, area))?;
    let says = to.takes(dragged, None)?;
    enter(ui, dragged, Some(area), says)
}

/// Lets what is `dragged` be dropped between the `count` rows of a [`bare`](super::bare_table::bare) `table`, wherever
/// the pointer is on it. A line shows the gap that it goes to. It is called where the table is drawn, directly after it.
pub fn drop_between(
    ui: &mut Ui<'_>,
    dragged: Option<&Dragged>,
    table: &Response,
    count: usize,
    to: &impl DropTarget,
) -> Option<Deed> {
    let area = ui.scroll_viewport(table)?;
    let dragged = dragged.filter(|_| is_over(ui, dragged, area))?;
    let gap = to.nearest(nearest_gap(ui, table, count)?);
    let says = to.takes(dragged, Some(gap))?;
    if says.is_ok() && !ui.input().released {
        scroll_at_edges(ui, table, area);
        let (top, accent) = (gap_top(ui, table, gap, size::DROP_LINE), ui.theme().accent);
        let line = ui.column().absolute().top(top).left(0).right(0).h(size::DROP_LINE);
        line.bg(accent).children(|_| {});
    }
    enter(ui, dragged, None, says)
}

/// Tells the window what happens here, and returns that once it was let go.
fn enter(ui: &Ui<'_>, dragged: &Dragged, area: Option<Rect>, says: Says) -> Option<Deed> {
    let deed = says.as_ref().ok().filter(|_| ui.input().released).map(|offer| offer.deed.clone());
    dragged.enter(area, says);
    deed
}

/// Scrolls the list `of`, which is seen in `area`, while the pointer is held near its upper or lower edge: the nearer,
/// the faster.
fn scroll_at_edges(ui: &mut Ui<'_>, of: &Response, area: Rect) {
    let now = ui.elapsed();
    let before = ui.local_mut("scrolled at", || now, |at| std::mem::replace(at, now));
    let (Some((_, y)), Some(list)) = (ui.input().pointer, ui.scroll_metrics(of)) else { return };
    let band = size::DRAG_EDGE.min(area.h / 4.0);
    let (up, down) = ((area.y + band - y).max(0.0), (y - area.bottom() + band).max(0.0));
    let passed = (now - before).min(Duration::from_secs_f32(motion::SCROLL_STEP)).as_secs_f32();
    let way = (down - up) / band * motion::DRAG_SCROLL * passed;
    let to = (list.offset + way).clamp(0.0, list.max_offset());
    let goes_on = (up > 0.0 && list.offset > 0.0) || (down > 0.0 && list.offset < list.max_offset());
    if goes_on {
        ui.set_scroll_offset(of, to);
        ui.request_repaint();
    }
}
