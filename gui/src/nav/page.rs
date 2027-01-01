//! The pages, what they are called, and which belongs to which.

use serde::{Deserialize, Serialize};

use super::NAV;

/// What the middle of the window shows.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Page {
    /// What to put on now.
    Home,
    /// The tracks of `Browse::source`.
    Tracks,
    /// All playlists.
    Playlists,
    /// All of them, as part of the library.
    Artists,
    Albums,
    Playing,
    Query,
    Discover,
    Services,
    Smart,
    Stats,
    /// The review of a year.
    Year,
    Upkeep,
    Settings,
    /// The guide for a new library.
    Setup,
    /// The other programs that Tarab uses.
    Programs,
    Activity,
}

impl Page {
    #[cfg(test)]
    pub const ALL: [Page; 17] = [
        Page::Home,
        Page::Tracks,
        Page::Playlists,
        Page::Artists,
        Page::Albums,
        Page::Playing,
        Page::Query,
        Page::Discover,
        Page::Services,
        Page::Smart,
        Page::Stats,
        Page::Year,
        Page::Upkeep,
        Page::Settings,
        Page::Setup,
        Page::Programs,
        Page::Activity,
    ];

    /// The entry of [`NAV`] that leads to it; `None` for what plays, which the player bar opens.
    pub fn entry(self) -> Option<Page> {
        match self {
            Page::Playing => None,
            Page::Smart => Some(Page::Playlists),
            Page::Year => Some(Page::Stats),
            Page::Setup | Page::Programs => Some(Page::Settings),
            Page::Artists | Page::Albums => Some(Page::Tracks),
            page => Some(page),
        }
    }

    /// Where Back leads when nothing was shown before it; `None` for a page that the sidebar has itself.
    pub fn parent(self) -> Option<Page> {
        match self {
            Page::Playing => Some(Page::Home),
            page => page.entry().filter(|entry| *entry != page),
        }
    }

    /// Whether it is there to look at and play music: there Space plays or pauses, whatever has the keyboard. On
    /// a page with forms it uses the box or button.
    pub fn is_about_music(self) -> bool {
        match self {
            Page::Home
            | Page::Tracks
            | Page::Playlists
            | Page::Artists
            | Page::Albums
            | Page::Playing
            | Page::Discover
            | Page::Stats
            | Page::Year => true,
            Page::Query
            | Page::Services
            | Page::Smart
            | Page::Upkeep
            | Page::Settings
            | Page::Setup
            | Page::Programs
            | Page::Activity => false,
        }
    }

    /// What it is called; [`Page::Tracks`] by what it shows.
    pub fn name(self) -> &'static str {
        match self {
            Page::Playing => "Now playing",
            Page::Smart => "Smart playlists",
            Page::Year => "Your year",
            Page::Setup => "Setup",
            Page::Programs => "Programs",
            Page::Artists => "Artists",
            Page::Albums => "Albums",
            page => {
                let mut items = NAV.iter().flat_map(|group| group.items);
                items.find(|item| item.page == page).map_or("Library", |item| item.name)
            }
        }
    }
}
