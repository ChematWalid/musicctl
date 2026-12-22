//! The pages of the window.

use cpui::IconName;
use serde::{Deserialize, Serialize};

/// What the middle of the window shows.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Page {
    /// The tracks of `Browse::source`.
    Tracks,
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
pub const MUSIC: [(Page, &str, IconName); 3] = [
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
