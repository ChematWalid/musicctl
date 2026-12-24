//! What the user can do about a problem.

use crate::nav::Command;
use crate::state::problem::Action;

/// The name of a button for `action`, and what it asks for.
pub fn remedy(action: Action) -> Option<(&'static str, Command)> {
    match action {
        Action::LoginSpotify | Action::LoginYtmusic | Action::LoginLastfm | Action::Accounts => {
            Some(("Open Accounts", Command::Accounts))
        }
        Action::Undo
        | Action::PreviewSync
        | Action::PruneOrphans
        | Action::MoveLibrary
        | Action::CountPlays
        | Action::EarlierDays
        | Action::Nothing => None,
    }
}
