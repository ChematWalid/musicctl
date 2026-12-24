//! How menus open: by a right click, by the key for it, and by a button.

use cpui::{Rect, Response, Scrollbar, Ui};

use super::Menu;
use super::panel::panel;
use crate::components::own_keys::take_keys;
use crate::theme::space;

/// What a menu is about, and where that is.
#[derive(Clone, Copy)]
pub struct Spot<'a> {
    /// What takes the right click.
    pub target: &'a Response,
    /// What has the keyboard then.
    pub keys: &'a Response,
    /// Where the menu opens by the keyboard: below this.
    pub place: Rect,
}

/// Whether the menu is open, and what was chosen in it.
pub struct Shown<E> {
    pub open: bool,
    pub event: Option<E>,
}

impl<'a> Spot<'a> {
    /// All of one widget.
    pub fn of(target: &'a Response) -> Spot<'a> {
        Spot { target, keys: target, place: target.rect() }
    }

    /// A widget of which this part takes the keyboard.
    pub fn with_keys(target: &'a Response, keys: &'a Response) -> Spot<'a> {
        Spot { target, keys, place: target.rect() }
    }
}

/// The menu for a right click on something, and for the key for menus while that has the keyboard. `menu` is
/// asked for while it is open.
pub fn menu_on<E>(ui: &mut Ui<'_>, spot: Spot<'_>, menu: impl FnOnce() -> Menu<E>) -> Shown<E> {
    ui.key(("menu", spot.target.id()), |ui| panel(ui, &spot, menu))
}

pub fn menu_button<E>(ui: &mut Ui<'_>, button: &Response, menu: impl FnOnce() -> Menu<E>) -> Shown<E> {
    let (at, height) = (button.rect(), ui.window_size().1);
    let most = at.y.max(height - at.bottom()) - 2.0 * space::PAGE;
    let event = ui.dropdown_menu(button).children(|ui| {
        take_keys();
        ui.scroll().w_fill().max_h(most).scrollbar(Scrollbar::Auto).children(|ui| menu().draw(ui))
    });
    Shown { open: event.is_some(), event: event.flatten() }
}
