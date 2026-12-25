//! Who draws the bar above the GUI.

/// Whether the GUI does without the bar of the system: then it draws the buttons for the window itself.
pub fn draws_own_bar() -> bool {
    cfg!(windows)
}
