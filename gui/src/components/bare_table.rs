//! A table that looks like a list.

use cpui::{Rect, Response, TableResponse, Theme, Ui};

use super::own_keys::is_press_passed;
use crate::theme::{size, space, track_row};

/// Draws a table whose covers make the rows: without a frame and lines, as CPUI has no option
/// for that, its covers in line with what is above it, and its header, which is as high as a row,
/// above what is visible.
///
/// The focus ring of CPUI is outside of the table, where it is cut, so it is drawn here.
pub fn bare(ui: &mut Ui<'_>, table: impl FnOnce(&mut Ui<'_>) -> TableResponse) -> TableResponse {
    let t = ui.theme();
    let plain = Theme { border: t.border.alpha(0.0), ..t };
    let out = -space::MEDIUM;
    let (by_keys, header) = (uses_keys(ui), drawn_row(&t));
    ui.stack().fill().children(|ui| {
        let window = ui.stack().absolute().top(0).bottom(0).left(out).right(out).overflow_hidden();
        window.children(|ui| {
            let all = ui.column().absolute().top(-header).bottom(0).left(0).right(0);
            let table = all.children(|ui| ui.with_theme(plain, table));
            if by_keys && table.response().focused() {
                let ring = ui.stack().absolute().top(0).bottom(0).left(0).right(0);
                ring.rounded(t.radius).border(space::HAIR, t.accent).children(|_| {});
            }
            table
        })
    })
}

/// Whether the keyboard was used last, and not the pointer: CPUI does not tell which one moved the focus.
fn uses_keys(ui: &mut Ui<'_>) -> bool {
    let (pressed, typed) = (ui.input().pressed, !ui.input().keys.is_empty());
    ui.local_mut(
        "by keys",
        || false,
        |by_keys| {
            *by_keys = !pressed && (typed || *by_keys);
            *by_keys
        },
    )
}

/// How high CPUI draws a row that is declared as high as `track_row`: it lets it grow with the text of the system once
/// more.
fn drawn_row(theme: &Theme) -> f32 {
    let declared = Theme { row_height: track_row(theme), ..theme.with_text_scale(1.0) };
    declared.with_text_scale(theme.text_scale).row_height
}

/// How far below the top of such a table its first row is now.
fn first_row(ui: &Ui<'_>, table: &Response) -> f32 {
    drawn_row(&ui.theme()) + size::TABLE_FRAME - ui.scroll_offset(table)
}

/// The gap between rows that is nearest to the pointer, in such a table of `count` rows: 0 is above the first.
pub fn nearest_gap(ui: &Ui<'_>, table: &Response, count: usize) -> Option<usize> {
    let (_, y) = ui.input().pointer?;
    let rows = (y - table.rect().y - first_row(ui, table)) / drawn_row(&ui.theme());
    Some((rows.round().max(0.0) as usize).min(count))
}

/// How far below the top of such a table a line of this `thickness` in `gap` is, within what is visible.
pub fn gap_top(ui: &Ui<'_>, table: &Response, gap: usize, thickness: f32) -> f32 {
    let height = drawn_row(&ui.theme());
    let top = first_row(ui, table) + gap as f32 * height - thickness / 2.0;
    top.min(table.rect().h - thickness).max(height)
}

/// Where `row` of such a table is now, for a menu below it; at an edge of what is visible if it is beyond it.
pub fn row_place(ui: &Ui<'_>, table: &Response, row: usize) -> Rect {
    let (all, height) = (table.rect(), drawn_row(&ui.theme()));
    let top = all.y + height;
    let place = all.y + first_row(ui, table) + row as f32 * height;
    let last = (all.bottom() - height).max(top);
    Rect::new(all.x + space::MEDIUM, place.clamp(top, last), all.w, height)
}

/// The row of such a table, of `count`, that has the pointer over it.
pub fn row_at(ui: &Ui<'_>, table: &Response, count: usize) -> Option<usize> {
    let (all, height) = (table.rect(), drawn_row(&ui.theme()));
    let (_, y) = ui.input().pointer.filter(|&(x, y)| all.contains(x, y))?;
    let row = ((y - all.y - first_row(ui, table)) / height).floor();
    (y > all.y + height && row >= 0.0 && (row as usize) < count).then_some(row as usize)
}

/// The one in which a link or button was clicked with the right button: the table itself does not know of that.
pub fn pressed_row(ui: &Ui<'_>, table: &Response, count: usize) -> Option<usize> {
    row_at(ui, table, count).filter(|_| is_press_passed())
}
