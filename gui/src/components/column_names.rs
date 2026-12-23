//! The names above the columns of a list. CPUI's own take clicks only on their line of text, and are as
//! high as a row.

use cpui::accesskit::Role;
use cpui::{Align, IconName, Ui};

use super::pressable::pressable;
use super::track_columns::Column;
use crate::state::sorting::{Order, SortKey};
use crate::theme::{size, space};

/// The room before the first column of [`bare`](super::bare_table::bare) tables, and between columns.
const GAP: f32 = 12.0;
/// The table has a line around it, which is not seen.
const LINE: f32 = 1.0;

/// Shows `order` at the column that has it. Returns what a chosen name sorts by.
pub fn column_names(ui: &mut Ui<'_>, columns: &[&Column], order: Order) -> Option<SortKey> {
    let mut chosen = None;
    ui.stack().w_fill().h(size::HIT).children(|ui| {
        let out = -space::MEDIUM;
        let row = ui.row().absolute().top(0).left(out).right(out).h(size::HIT);
        row.px(GAP + LINE).gap(GAP).children(|ui| {
            for column in columns {
                // By its name: it keeps the keyboard when the grips before it come or go.
                chosen = ui.key(column.title, |ui| cell(ui, column, order)).or(chosen);
            }
        });
    });
    chosen
}

/// Returns what `column` sorts by if it was chosen.
fn cell(ui: &mut Ui<'_>, column: &Column, order: Order) -> Option<SortKey> {
    let cell = ui.stack().h(size::HIT);
    let cell = match column.width {
        Some(width) => cell.w(width),
        None => cell.w_fill(),
    };
    cell.children(|ui| match column.sort {
        Some(key) => name(ui, column, key, order).then_some(key),
        None => {
            plain(ui, column);
            None
        }
    })
}

/// The name of a column that cannot be sorted by.
fn plain(ui: &mut Ui<'_>, column: &Column) {
    ui.row().fill().items_center().when(column.align == Align::End, |row| row.justify_end()).children(|ui| {
        ui.text(column.title).muted().text_sm().font_bold();
    });
}

/// The name of a column that sorts by `key`. Returns whether it was chosen.
fn name(ui: &mut Ui<'_>, column: &Column, key: SortKey, order: Order) -> bool {
    let sorted = (order.key == key).then_some(order);
    let direction = sorted.and_then(|order| Some(key.directions()?[usize::from(order.reversed)]));
    let end = column.align == Align::End;
    // Wider than the column, so that the light under the pointer does not touch the text.
    let area = ui.stack().absolute().top(0).left(-space::TIGHT).right(-space::TIGHT).h(size::HIT);
    area.children(|ui| {
        let (pressed, _) = pressable(ui, (Role::ColumnHeader, column.title), size::HIT, direction, |ui| {
            let row = ui.row().fill().px(space::TIGHT).gap(space::TIGHT).items_center();
            row.when(end, |row| row.justify_end()).children(|ui| {
                // The arrow first, so that the name stays in line with its numbers.
                if end {
                    arrow(ui, sorted);
                }
                let text = ui.text(column.title).text_sm().font_bold();
                drop(if sorted.is_some() { text } else { text.muted() });
                if !end {
                    arrow(ui, sorted);
                }
            });
        });
        pressed
    })
}

fn arrow(ui: &mut Ui<'_>, sorted: Option<Order>) {
    let Some(order) = sorted else { return };
    let icon = if order.is_descending() { IconName::ArrowDown } else { IconName::ArrowUp };
    ui.icon(icon).size(size::PIN);
}
