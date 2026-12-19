//! The pages of the window.

use cpui::IconName;

/// What the middle of the window shows.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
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

/// Those in the sidebar below the library, in order.
pub const PAGES: [(Page, &str, IconName); 9] = [
    (Page::Playing, "Now playing", IconName::Mic),
    (Page::Discover, "Discover", IconName::Sparkle),
    (Page::Query, "Query", IconName::Terminal),
    (Page::Smart, "Smart playlists", IconName::Star),
    (Page::Stats, "Statistics", IconName::History),
    (Page::Services, "Sync and services", IconName::Sync),
    (Page::Upkeep, "Maintenance", IconName::Wrench),
    (Page::Settings, "Settings", IconName::Settings),
    (Page::Activity, "Activity", IconName::Clock),
];
