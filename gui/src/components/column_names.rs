//! The names above the columns of a list. CPUI's own take clicks only on their line of text, and are as
//! high as a row.

use cpui::accesskit::Role;
use cpui::{Align, IconName, Sizing, TableColumn, Theme, Ui};

use super::pressable::Pressable;
use crate::state::sorting::{Key, Order};
use crate::theme::{grown, size, space};

/// The room before the first column of [`bare`](super::bare_table::bare) tables, and between columns.
const GAP: f32 = 12.0;
/// The table has a line around it, which is not seen.
const LINE: f32 = 1.0;

/// The top of a column.
#[derive(Clone, Copy)]
pub struct ColumnName<K> {
    pub title: &'static str,
    /// What a click on it sorts by.
    pub sort: Option<K>,
    /// Fixed at the usual text size, or a share of the room that the others leave.
    pub width: Sizing,
    pub align: Align,
}

impl<K> ColumnName<K> {
    /// The column as CPUI takes it.
    pub fn declare(&self, theme: &Theme) -> TableColumn<'static> {
        TableColumn::new(self.title).align(self.align).w(self.drawn(theme))
    }

    /// Its width with the text size of the system. One without a name has icons, which stay as they are.
    fn drawn(&self, theme: &Theme) -> Sizing {
        match self.width {
            Sizing::Fixed(width) if !self.title.is_empty() => Sizing::Fixed(grown(theme, width)),
            share => share,
        }
    }
}

/// Shows `order` at the column that has it. Returns what a chosen name sorts by.
///
/// A column that sorts is known by its name: it keeps the keyboard when the grips before it come or go. The
/// others take no keyboard, and several have no name.
pub fn column_names<K: Key>(
    ui: &mut Ui<'_>,
    columns: impl Iterator<Item = ColumnName<K>>,
    order: Order<K>,
) -> Option<K> {
    let mut chosen = None;
    ui.stack().w_fill().h(size::HIT).children(|ui| {
        let out = -space::MEDIUM;
        let row = ui.row().absolute().top(0).left(out).right(out).h(size::HIT);
        row.px(GAP + LINE).gap(GAP).children(|ui| {
            for column in columns {
                chosen = match column.sort {
                    Some(_) => ui.key(column.title, |ui| cell(ui, &column, order)),
                    None => cell(ui, &column, order),
                }
                .or(chosen);
            }
        });
    });
    chosen
}

/// Returns what `column` sorts by if it was chosen.
fn cell<K: Key>(ui: &mut Ui<'_>, column: &ColumnName<K>, order: Order<K>) -> Option<K> {
    let width = column.drawn(&ui.theme());
    let cell = ui.stack().h(size::HIT).w(width);
    cell.children(|ui| match column.sort {
        Some(key) => name(ui, column, key, order).then_some(key),
        None => {
            plain(ui, column);
            None
        }
    })
}

/// The name of a column that cannot be sorted by.
fn plain<K>(ui: &mut Ui<'_>, column: &ColumnName<K>) {
    ui.row().fill().items_center().when(column.align == Align::End, |row| row.justify_end()).children(|ui| {
        ui.text(column.title).muted().text_sm().font_bold();
    });
}

/// The name of a column that sorts by `key`. Returns whether it was chosen.
///
/// The area is wider than the column, so that the light under the pointer does not touch the text. At the end
/// of a column the arrow is first, so that the name stays in line with its numbers.
fn name<K: Key>(ui: &mut Ui<'_>, column: &ColumnName<K>, key: K, order: Order<K>) -> bool {
    let sorted = (order.key == key).then_some(order);
    let direction = sorted.and_then(Order::direction);
    let end = column.align == Align::End;
    let area = ui.stack().absolute().top(0).left(-space::TIGHT).right(-space::TIGHT).h(size::HIT);
    area.children(|ui| {
        let area = Pressable {
            role: Role::ColumnHeader,
            name: column.title,
            about: direction.unwrap_or_default(),
            height: size::HIT,
            chosen: sorted.is_some(),
        };
        let pressed = area.show(ui, |ui| {
            let row = ui.row().fill().px(space::TIGHT).gap(space::TIGHT).items_center();
            row.when(end, |row| row.justify_end()).children(|ui| {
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
        pressed.used
    })
}

fn arrow<K: Key>(ui: &mut Ui<'_>, sorted: Option<Order<K>>) {
    let Some(order) = sorted else { return };
    let icon = if order.is_descending() { IconName::ArrowDown } else { IconName::ArrowUp };
    ui.icon(icon).size(size::PIN);
}
