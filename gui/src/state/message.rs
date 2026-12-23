//! Short messages at the edge of the window. All of them are made here.

use std::cell::Cell;
use std::fmt::Display;

use cpui::{Toast, Ui};

/// CPUI hides a new message at first, measures it the second time and puts it in its place the third. With
/// motion off it does not ask to be drawn again for that.
const DRAWN_AGAIN: u8 = 2;

thread_local! {
    /// How often the window is still to be drawn. Here, as whoever has a message has only the [`Ui`].
    static DUE: Cell<u8> = const { Cell::new(0) };
}

/// Shows `text`. The window is drawn until it is in its place.
pub fn message<'u, 'a>(ui: &'u mut Ui<'a>, text: impl Display) -> Toast<'u, 'a> {
    DUE.set(DRAWN_AGAIN);
    ui.toast(text)
}

/// Has the window drawn again for new messages. For the end of every time that it is drawn.
pub fn place_messages(ui: &mut Ui<'_>) {
    let due = DUE.get();
    if due > 0 {
        DUE.set(due - 1);
        ui.request_repaint();
    }
}
