//! Where the window can go and what keys and toasts can ask for: names that every part of it knows.

use cpui::{IconName, Keymap};
use serde::{Deserialize, Serialize};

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
    Upkeep,
    Settings,
    Activity,
}

/// An entry of the sidebar.
pub struct NavItem {
    /// [`Page::Tracks`] stands for the whole library.
    pub page: Page,
    pub name: &'static str,
    pub icon: IconName,
    /// What goes there from the keyboard.
    pub key: Option<Command>,
}

/// Entries that belong together.
pub struct NavGroup {
    pub id: &'static str,
    pub title: Option<&'static str>,
    /// Stands for all of it in the rail.
    pub icon: IconName,
    pub items: &'static [NavItem],
    /// Whether it opens and closes, by its title.
    pub closable: bool,
}

const fn item(page: Page, name: &'static str, icon: IconName, key: Option<Command>) -> NavItem {
    NavItem { page, name, icon, key }
}

/// What is in the sidebar, in order. The playlists are below the first group.
pub const NAV: &[NavGroup] = &[
    NavGroup {
        id: "music",
        title: None,
        icon: IconName::Music,
        items: &[
            item(Page::Home, "Home", IconName::Home, Some(Command::Home)),
            item(Page::Tracks, "Library", IconName::Music, Some(Command::Library)),
            item(Page::Playlists, "Playlists", IconName::Layers, Some(Command::Playlists)),
            item(Page::Discover, "Discover", IconName::Sparkle, Some(Command::Discover)),
            item(Page::Stats, "Statistics", IconName::History, None),
        ],
        closable: false,
    },
    NavGroup {
        id: "tools",
        title: Some("Tools"),
        icon: IconName::Wrench,
        items: &[
            item(Page::Query, "Query", IconName::Terminal, None),
            item(Page::Services, "Sync and services", IconName::Sync, None),
            item(Page::Upkeep, "Maintenance", IconName::Wrench, None),
            item(Page::Activity, "Activity", IconName::Clock, None),
        ],
        closable: true,
    },
    NavGroup {
        id: "settings",
        title: None,
        icon: IconName::Settings,
        items: &[item(Page::Settings, "Settings", IconName::Settings, Some(Command::Settings))],
        closable: false,
    },
];

impl NavGroup {
    pub fn has(&self, page: Page) -> bool {
        self.items.iter().any(|item| item.page == page)
    }
}

impl Page {
    #[cfg(test)]
    pub const ALL: [Page; 14] = [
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
        Page::Upkeep,
        Page::Settings,
        Page::Activity,
    ];

    /// The entry of [`NAV`] that leads to it; `None` for what plays, which the player bar opens.
    pub fn entry(self) -> Option<Page> {
        match self {
            Page::Playing => None,
            Page::Smart => Some(Page::Playlists),
            Page::Artists | Page::Albums => Some(Page::Tracks),
            page => Some(page),
        }
    }

    /// What it is called; [`Page::Tracks`] by what it shows.
    pub fn name(self) -> &'static str {
        match self {
            Page::Playing => "Now playing",
            Page::Smart => "Smart playlists",
            Page::Artists => "Artists",
            Page::Albums => "Albums",
            page => {
                let mut items = NAV.iter().flat_map(|group| group.items);
                items.find(|item| item.page == page).map_or("Library", |item| item.name)
            }
        }
    }
}

cpui::actions! {
    pub enum Command {
        /// Undoes the last change to a playlist or to what plays next, or the undo.
        Undo = "undo",
        PlayPause = "play-pause",
        Search = "search",
        /// Likes the song that plays, or no longer.
        Like = "like",
        /// Goes to the place before this one.
        Back = "back",
        MoveUp = "move-up",
        MoveDown = "move-down",
        /// Opens the menu of what has the keyboard.
        Menu = "menu",
        /// Opens or closes the details of the selected song.
        Details = "details",
        /// Shows the playlist in its own order, in which songs can be moved.
        OwnOrder = "own-order",
        /// Previews the song after the one that could not be played.
        NextPreview = "next-preview",
        Home = "home",
        Library = "library",
        Playlists = "playlists",
        Discover = "discover",
        /// Shows what plays.
        Playing = "playing",
        Settings = "settings",
        Activity = "activity",
        /// Makes the sidebar a rail of icons, or wide again.
        Sidebar = "sidebar",
        /// Shows the logins.
        Accounts = "accounts",
        /// Shows where a song is added by its link.
        AddSong = "add-song",
    }
}

pub fn keymap() -> Keymap {
    // No Space, and no Up and Down: lists and buttons take those, whatever is held with them.
    Keymap::new()
        .bind("mod-z", Command::Undo)
        .bind("mod-p", Command::PlayPause)
        .bind("mod-f", Command::Search)
        .bind("alt-left", Command::Back)
        .bind("/", Command::Search)
        .bind("alt-u", Command::MoveUp)
        .bind("alt-d", Command::MoveDown)
        .bind("i", Command::Details)
        .bind("mod-1", Command::Home)
        .bind("mod-2", Command::Library)
        .bind("mod-3", Command::Playlists)
        .bind("mod-4", Command::Discover)
        .bind("mod-5", Command::Playing)
        .bind("mod-,", Command::Settings)
        .bind("mod-b", Command::Sidebar)
        .bind("l", Command::Like)
        // CPUI does not pass on the key for menus itself.
        .bind("shift-f10", Command::Menu)
}
