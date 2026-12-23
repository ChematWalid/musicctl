//! The menu of a row of a table, for the row of the keyboard or the one that was clicked.

use std::collections::BTreeSet;

use cpui::{Response, Ui};

use super::{Menu, Shown, Spot, menu_on};
use crate::components::bare_table::{pressed_row, row_place};
use crate::nav::Command;

/// Puts the `cursor` of a table of `count` rows on the row that was clicked with the right button, and back to
/// where it was `before` when a menu is open over it: the table gets the keys of that too. Returns whether one is.
pub fn hold_cursor(
    ui: &mut Ui<'_>,
    table: &Response,
    count: usize,
    (cursor, before): (&mut Option<usize>, Option<usize>),
) -> bool {
    let open = ui.local("menu", || false) && !ui.input().pressed && !ui.input().secondary;
    if open {
        *cursor = before;
    }
    *cursor = pressed_row(ui, table, count).or(*cursor);
    open
}

/// Selects the row of a table of `count` rows that a menu is asked for, if it is not selected.
pub fn choose_row(
    ui: &Ui<'_>,
    table: &Response,
    count: usize,
    (selection, cursor): (&mut BTreeSet<usize>, &mut Option<usize>),
) {
    if let Some(row) = pressed_row(ui, table, count) {
        *cursor = Some(row);
        if !selection.contains(&row) {
            *selection = [row].into();
        }
    }
    if table.focused() && ui.action(Command::Menu) && selection.is_empty() && count > 0 {
        selection.insert(*cursor.get_or_insert(0));
    }
}

/// The menu of the row `cursor`, below it. Also tells `hold_cursor` whether it is open.
pub fn row_menu_on<E>(
    ui: &mut Ui<'_>,
    table: &Response,
    cursor: Option<usize>,
    menu: impl FnOnce(usize) -> Menu<E>,
) -> Option<E> {
    let shown = cursor.map(|row| {
        let spot = Spot { target: table, keys: table, place: row_place(ui, table, row) };
        menu_on(ui, spot, || menu(row))
    });
    let Shown { open, event } = shown.unwrap_or(Shown { open: false, event: None });
    ui.local_mut("menu", || false, |kept| *kept = open);
    event
}
