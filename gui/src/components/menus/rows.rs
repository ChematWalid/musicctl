//! The menu of a row of a table, for the row of the keyboard or the one that was clicked.

use cpui::{Response, TableResponse, Ui};

use super::{Menu, Shown, Spot, menu_on};
use crate::components::bare_table::{pressed_row, row_place};
use crate::components::own_keys::are_keys_kept;
use crate::nav::Command;
use crate::state::selection::{Selectable, Selection};

/// Puts the `cursor` of a table of `count` rows on the row that was clicked with the right button, and back to
/// where it was `before` when a menu is open over it: the table gets the keys of that too. Returns whether one is.
pub fn hold_cursor(
    ui: &mut Ui<'_>,
    table: &Response,
    count: usize,
    (cursor, before): (&mut Option<usize>, Option<usize>),
) -> bool {
    let shown = ui.local("menu", || false);
    let open = is_for_menu(ui, shown);
    if open {
        *cursor = before;
    }
    *cursor = pressed_row(ui, table, count).or(*cursor);
    open
}

/// Whether the keys that a table got are for the menu that is `open` over it.
pub fn is_for_menu(ui: &Ui<'_>, open: bool) -> bool {
    open && !ui.input().pressed && !ui.input().secondary
}

/// The one way from a table of `items` to what is selected in it. CPUI has changed the `selection` by clicks and
/// arrows; this adds the other keys and what a menu is asked for, and leaves it as it was `before` while one is
/// open. Returns whether it changed.
pub fn select_rows(
    ui: &Ui<'_>,
    table: &TableResponse,
    items: &[impl Selectable],
    (selection, before): (&mut Selection, &Selection),
    menu_open: bool,
) -> bool {
    let area = table.response();
    choose_row(ui, &area, items.len(), selection);
    if let Some(row) = selection.cursor.filter(|_| area.focused() && ui.action(Command::Mark)) {
        selection.toggle(row);
    }
    if is_for_menu(ui, menu_open) {
        selection.clone_from(before);
        return false;
    }
    selection.rows.retain(|&row| items.get(row).is_some_and(|item| item.key().is_some()));
    if table.changed() {
        selection.marking = ui.input().command || ui.input().shift;
    }
    table.changed()
}

/// The keys that select all `items`, or none. For lists on a page that has no other use for them.
pub fn all_or_none(ui: &Ui<'_>, items: &[impl Selectable], selection: &mut Selection) {
    if are_keys_kept() {
        return;
    }
    if ui.action(Command::SelectAll) {
        selection.all(items);
    }
    if ui.action(Command::Clear) {
        selection.clear();
    }
}

/// Selects the row of a table of `count` rows that a menu is asked for, if it is not selected.
fn choose_row(ui: &Ui<'_>, table: &Response, count: usize, selection: &mut Selection) {
    if let Some(row) = pressed_row(ui, table, count) {
        selection.cursor = Some(row);
        if !selection.contains(&row) {
            selection.rows = [row].into();
        }
    }
    if table.focused() && ui.action(Command::Menu) && selection.is_empty() && count > 0 {
        selection.rows.insert(*selection.cursor.get_or_insert(0));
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
