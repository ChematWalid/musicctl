//! What Undo takes back.

use super::smart::Unsaved;

/// What was changed last.
#[derive(Clone, Debug, PartialEq)]
pub enum Undo {
    /// Of one change.
    Playlists(Vec<String>),
    /// Those of this file.
    Tags(String),
    /// The lyrics of this file.
    Lyrics(String),
    /// What plays next.
    Queue,
    /// The suggestion with this address was dismissed.
    Dismissed(String),
    Rule(Box<Unsaved>),
    /// The themes, and which one is on.
    Themes,
}
