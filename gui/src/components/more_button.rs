//! The "…" of a row, which opens the same menu as a right click on the row.

use cpui::{IconName, Response, Ui};

use super::menus::{Menu, Shown, Spot, menu_button, menu_on};

/// Draws the button in the row of `name`.
pub fn more_button(ui: &mut Ui<'_>, name: &str) -> Response {
    let more = ui.button(format_args!("More about {name}")).icon(IconName::More).icon_only();
    more.ghost().large().tooltip("More").response()
}

/// The menu of a row that has this button: for the button, for a right click on `row` and for the key.
pub fn row_menu<E>(ui: &mut Ui<'_>, row: &Response, more: &Response, menu: impl Fn() -> Menu<E>) -> Shown<E> {
    let button = menu_button(ui, more, &menu);
    if button.open { button } else { menu_on(ui, Spot::with_keys(row, more), menu) }
}
