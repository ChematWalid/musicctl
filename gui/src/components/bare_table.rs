//! A table that looks like a list.

use cpui::{Rect, Response, Theme, Ui};

use super::own_keys::is_press_passed;
use crate::theme::{size, space};

/// Draws a table whose covers make the rows: without a frame and lines, as CPUI has no option
/// for that, its covers in line with what is above it, and its header, which is as high as a row,
/// above what is visible.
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

/// Where `row` of such a table is now, for a menu below it; at an edge of what is visible if it is beyond it.
pub fn row_place(ui: &Ui<'_>, table: &Response, row: usize) -> Rect {
    let all = table.rect();
    let top = all.y + size::TRACK_ROW;
    let place = top + size::TABLE_FRAME + row as f32 * size::TRACK_ROW - ui.scroll_offset(table);
    let last = (all.bottom() - size::TRACK_ROW).max(top);
    Rect::new(all.x + space::MEDIUM, place.clamp(top, last), all.w, size::TRACK_ROW)
}

/// The row of such a table, of `count`, in which a link or button was clicked with the right button: the table
/// itself does not know of that.
pub fn pressed_row(ui: &Ui<'_>, table: &Response, count: usize) -> Option<usize> {
    let (_, y) = ui.input().pointer.filter(|_| is_press_passed())?;
    let top = table.rect().y + size::TRACK_ROW + size::TABLE_FRAME - ui.scroll_offset(table);
    let row = ((y - top) / size::TRACK_ROW).floor();
    (row >= 0.0 && (row as usize) < count).then_some(row as usize)
}
