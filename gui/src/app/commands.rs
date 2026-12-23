//! What keys and toasts can ask for.

use cpui::Keymap;

cpui::actions! {
    pub enum Command {
        /// Undoes the last change to a playlist or to what plays next, or the undo.
        Undo = "undo",
        PlayPause = "play-pause",
        Search = "search",
        MoveUp = "move-up",
        MoveDown = "move-down",
        /// Opens or closes the details of the selected song.
        Details = "details",
        /// Shows the playlist in its own order, in which songs can be moved.
        OwnOrder = "own-order",
        Activity = "activity",
        /// Shows the logins.
        Accounts = "accounts",
    }
}

pub fn keymap() -> Keymap {
    // No arrow keys or Space: lists and buttons take those, whatever is held with them.
    Keymap::new()
        .bind("mod-z", Command::Undo)
        .bind("mod-p", Command::PlayPause)
        .bind("mod-f", Command::Search)
        .bind("alt-u", Command::MoveUp)
        .bind("alt-d", Command::MoveDown)
        .bind("i", Command::Details)
}
