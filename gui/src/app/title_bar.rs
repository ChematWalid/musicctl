//! What the bar of the system does, where the GUI has none: its buttons, and dragging the window.

use cpui::{Place, Side, Ui};

use super::{Gui, dialogs};
use crate::components::window_buttons::{WindowEvent, window_buttons};
use crate::theme::size;

impl Gui {
    /// The empty top of the sidebar and the page moves the window. What is drawn later lies above it and is
    /// pressed as ever.
    pub(super) fn drag_area(&self, ui: &mut Ui<'_>) {
        if self.shared.opened.own_bar {
            let area = ui.row().absolute().top(0).left(0).right(0).h(size::WINDOW_BUTTON.1);
            area.drag_window().children(|_| {});
        }
    }

    /// The buttons, below menus and above dialogs, so that the window can be closed while one is open. This is called
    /// before and after everything else, and draws them once.
    pub(super) fn window_buttons(&self, ui: &mut Ui<'_>, above: bool) {
        if !self.shared.opened.own_bar || above != dialogs::is_any_open(ui) {
            return;
        }
        let (width, height) = (3.0 * size::WINDOW_BUTTON.0, size::WINDOW_BUTTON.1);
        let event = ui.key("window-buttons", |ui| {
            ui.overlay(Place::Edge(Side::Right))
                .w(width)
                .h(height)
                .children(|ui| ui.row().fill().drag_window().children(window_buttons))
        });
        match event {
            Some(WindowEvent::Minimize) => ui.minimize_window(),
            Some(WindowEvent::Maximize(maximized)) => ui.set_window_maximized(maximized),
            Some(WindowEvent::Close) => ui.request_close(),
            None => {}
        }
    }
}
