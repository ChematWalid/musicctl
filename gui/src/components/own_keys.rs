//! What a part of the page tells the rest of the window, or what is around it, in one frame: that it keeps the
//! keys for itself, and that it was clicked with the right button but has no menu.
//!
//! Both can be anywhere in a page, and CPUI tells neither which widget has the keyboard nor what is around the one
//! that was pressed. So they belong to the thread that draws the window.

use std::cell::Cell;

use cpui::{Response, Ui};

thread_local! {
    static KEYS: Cell<bool> = const { Cell::new(false) };
    static KEPT: Cell<bool> = const { Cell::new(false) };
    static PRESS: Cell<bool> = const { Cell::new(false) };
}

/// Begins a frame, with a dialog `in_front` of the page or not. Returns whether something has the keys for itself: a
/// dialog, or in the last frame a field that is typed in or a menu.
pub fn begin_frame(in_front: bool) -> bool {
    PRESS.set(false);
    KEPT.set(KEYS.replace(false) || in_front);
    KEPT.get()
}

/// The same for a page that has keys of its own.
pub fn are_keys_kept() -> bool {
    KEPT.get()
}

/// Keeps the keys. For every frame in which it is open or typed in.
pub fn take_keys() {
    KEYS.set(true);
}

/// The same while the keyboard is in `field`: a text, or a list of choices that Space opens.
pub fn keep_keys(field: &Response) {
    if field.focused() {
        take_keys();
    }
}

/// Notes a right click on a link or button, for the menu of the row that it is in.
///
/// A text with links tells only that the pointer is on one of them.
pub fn pass_press(ui: &Ui<'_>, widget: &Response) {
    if ui.input().secondary && widget.hovered() {
        PRESS.set(true);
    }
}

/// Whether what was drawn last passed on a right click.
pub fn is_press_passed() -> bool {
    PRESS.get()
}

/// The same, for the one that uses it.
pub fn take_press() -> bool {
    PRESS.replace(false)
}
