//! Where the window can go and what keys and toasts can ask for: names that every part of it knows.

use cpui::{IconName, Keymap};
use serde::{Deserialize, Serialize};

/// What the middle of the window shows.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Page {
    /// The tracks of `Browse::source`.
    Tracks,
    /// All playlists.
    Playlists,
    Playing,
    Query,
    Discover,
    Services,
    Smart,
    Stats,
    Upkeep,
    Settings,
    Activity,
}

/// Those about music, in the sidebar below the library, in order.
pub const MUSIC: [(Page, &str, IconName); 4] = [
    (Page::Playlists, "Playlists", IconName::Layers),
    (Page::Playing, "Now playing", IconName::Mic),
    (Page::Discover, "Discover", IconName::Sparkle),
    (Page::Stats, "Statistics", IconName::History),
];

/// Those that work on the library, below the playlists.
pub const TOOLS: [(Page, &str, IconName); 6] = [
    (Page::Query, "Query", IconName::Terminal),
    (Page::Smart, "Smart playlists", IconName::Star),
    (Page::Services, "Sync and services", IconName::Sync),
    (Page::Upkeep, "Maintenance", IconName::Wrench),
    (Page::Settings, "Settings", IconName::Settings),
    (Page::Activity, "Activity", IconName::Clock),
];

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
        /// Previews the song after the one that could not be played.
        NextPreview = "next-preview",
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
