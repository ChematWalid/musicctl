//! The right edge of the sidebar, by which it is made wider.

use cpui::accesskit::Role;
use cpui::{CursorIcon, Key, Sizing, Ui};

use crate::theme::size;

const KEYS: [Key; 4] = [Key::Left, Key::Right, Key::Home, Key::End];

/// Over the edge of a sidebar that is `width` wide and begins at the left of the window. Returns the width
/// that the user wants: dragged there, set with the keys, or the usual one after a double click.
///
/// The width changes only once the pointer has moved: a click on the edge is no wish.
pub fn edge(ui: &mut Ui<'_>, width: f32) -> Option<f32> {
    let t = ui.theme();
    let place = ui.column().absolute().top(0).bottom(0).right(0).w(size::EDGE);
    let area = place.children(|ui| {
        let area = ui.canvas(size::EDGE, Sizing::FILL).keys(&KEYS).aria_role(Role::Splitter);
        let area = area.aria_label("Width of the sidebar");
        let (min, max) = (f64::from(size::RAIL), f64::from(size::SIDEBAR_MAX));
        area.aria_range(f64::from(width), min, max).paint(|_| {})
    });
    let used = area.hovered() || area.pressed() || area.focused();
    if used {
        let line = ui.column().absolute().top(0).bottom(0).right(0).w(size::DROP_LINE);
        line.bg(if area.hovered() { t.border_strong } else { t.accent }).children(|_| {});
    }
    if area.hovered() || area.pressed() {
        ui.set_cursor(CursorIcon::ResizeHorizontal);
    }
    if area.double_clicked() {
        return Some(size::SIDEBAR);
    }
    let dragged = ui.pointer().map(|(x, _)| x).filter(|x| area.pressed() && (x - width).abs() > size::EDGE);
    let steps = [
        (Key::Left, width - size::EDGE_STEP),
        (Key::Right, (width + size::EDGE_STEP).max(size::SIDEBAR_MIN)),
        (Key::Home, size::SIDEBAR_MIN),
        (Key::End, size::SIDEBAR_MAX),
    ];
    let step = steps.into_iter().find(|&(key, _)| ui.key_pressed_on(&area, key));
    dragged.or(step.map(|(_, width)| width))
}
