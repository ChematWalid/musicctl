//! The notes of a release in a box of their own: they scroll, with the arrow keys too, so that what is below stays in
//! sight.

use cpui::accesskit::Role;
use cpui::{Key, Response, Scrollbar, Sizing, Ui};

use super::notes::notes;
use crate::text::full_day;
use crate::theme::{grown, size, space};

pub const WHAT_IS_NEW: &str = "What is new";

const KEYS: [Key; 7] = [Key::Up, Key::Down, Key::PageUp, Key::PageDown, Key::Home, Key::End, Key::Enter];

/// The dialog has so much `around` it at the usual text size. Returns the part that takes the keyboard.
pub fn notes_box(ui: &mut Ui<'_>, text: &str, around: f32) -> Response {
    let theme = ui.theme();
    let room = ui.window_size().1 - size::AROUND_DIALOG - grown(&theme, around);
    let height = room.clamp(size::NOTES_MIN, size::VERSIONS_MAX);
    let frame = ui.stack().w_fill().h(height).border(1, theme.border).rounded(theme.radius);
    frame.children(|ui| {
        let keys = ui.canvas(Sizing::FILL, height).keys(&KEYS).rounded(theme.radius);
        let keys = keys.aria_role(Role::Document).aria_label(WHAT_IS_NEW).pointer_events_none().paint(|_| {});
        let area = ui.scroll().scrollbar(Scrollbar::Auto).fill();
        let area = area.px(space::MEDIUM).py(space::SMALL).gap(space::SMALL);
        let ((), area) = area.children_with_response(|ui| match text.trim() {
            "" => drop(ui.text("Nothing was written about this version.").muted().w_fill()),
            text => notes(ui, text),
        });
        scroll_by_keys(ui, &keys, &area);
        keys
    })
}

fn scroll_by_keys(ui: &mut Ui<'_>, keys: &Response, area: &Response) {
    let Some(metrics) = ui.scroll_metrics(area) else { return };
    let (line, page, end) = (size::NOTES_LINE, metrics.viewport - size::NOTES_LINE, metrics.max_offset());
    let ways = [-line, line, -page, page, -end, end];
    let way = KEYS.iter().zip(ways).find(|(key, _)| ui.key_pressed_on(keys, **key));
    if let Some((_, way)) = way {
        ui.set_scroll_offset(area, (metrics.offset + way).clamp(0.0, end));
    }
}

/// The day of a release, which musicctl gives with its time.
pub fn day(published: &str) -> String {
    published.get(..10).map(full_day).unwrap_or_default()
}
