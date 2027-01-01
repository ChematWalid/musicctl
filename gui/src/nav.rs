//! Where the window can go and what keys and toasts can ask for: names that every part of it knows.

mod keys;
mod page;

use cpui::IconName;

pub use self::keys::{Group, KEYS, KeyLine, USUAL_LOOK, keymap, with_key};
pub use self::page::Page;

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

cpui::actions! {
    pub enum Command {
        /// Undoes the last change to a playlist or to what plays next, or the undo.
        Undo = "undo",
        PlayPause = "play-pause",
        Stop = "stop",
        Next = "next",
        Previous = "previous",
        /// Skips a few seconds of the song, or goes back.
        Forward = "forward",
        Rewind = "rewind",
        Louder = "louder",
        Quieter = "quieter",
        Mute = "mute",
        /// Goes to the next mode.
        Shuffle = "shuffle",
        Repeat = "repeat",
        /// Shows what comes after the song that plays.
        UpNext = "up-next",
        /// Selects the row that has the keyboard, or no longer.
        Mark = "mark",
        SelectAll = "select-all",
        /// Takes back the selection, the filter or the search: one of them at a time.
        Clear = "clear",
        /// Takes the selected songs out of the playlist.
        Remove = "remove",
        Rename = "rename",
        /// Lists all keys.
        Help = "help",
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
        /// Goes back to the look that the GUI has at first.
        UsualLook = "usual-look",
        /// Closes the GUI and opens it again.
        Restart = "restart",
        /// Draws the colours of the theme as they are, also where they are hard to see.
        KeepColours = "keep-colours",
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
        /// Shows on which days there is a new playlist.
        Days = "days",
        /// Shows what can be synced.
        Services = "services",
        /// Shows the folders of the library.
        Folders = "folders",
        /// Shows the other programs that Tarab uses.
        Programs = "programs",
        /// Shows where songs are added from a folder.
        Songs = "songs",
        /// Shows what the user likes.
        Taste = "taste",
        /// Shows the smart playlists and rules to begin with.
        Rules = "rules",
        /// Puts the last settings that could be read in the place of a broken file.
        RestoreSettings = "restore-settings",
        /// Says what is lost without the damaged files of Tarab, and goes on without them.
        SetAside = "set-aside",
        /// Looks for the disk of the library again.
        LookAgain = "look-again",
        /// Goes on with a folder of the library that is empty and another one than before.
        KeepLibrary = "keep-library",
        /// Counts what is played from now on.
        CountPlays = "count-plays",
        /// Lets the user choose the file with the plays of earlier years.
        ImportPlays = "import-plays",
        /// Copies the playlists to the players again.
        UpdatePlayers = "update-players",
        /// Shows what a sync would delete because no playlist has it.
        Orphans = "orphans",
        /// Shows the songs that are in no playlist.
        InNoPlaylist = "in-no-playlist",
        /// Looks for songs that are there twice, and shows them.
        Duplicates = "duplicates",
        /// Opens the web page about this version.
        News = "news",
        /// Shows the newer version of Tarab.
        SeeUpdate = "see-update",
        /// Begins again with an update that did not work.
        UpdateAgain = "update-again",
        /// Puts the new version in place now.
        RestartForUpdate = "restart-for-update",
        /// Shows where a song is added by its link.
        AddSong = "add-song",
        /// Shows what came of the last push to YouTube Music.
        Pushed = "pushed",
        /// Looks for what is wrong with the library, and shows it.
        Problems = "problems",
        /// Shows the words that filters and queries are made of.
        QueryWords = "query-words",
        /// Opens the playlist that the last message offers.
        OpenOffered = "open-offered",
        /// Writes down the lyrics of a song for which none were found, by listening to it.
        WriteLyrics = "write-lyrics",
        /// Opens the lyrics again that were changed and not saved.
        GoOnWithLyrics = "go-on-with-lyrics",
    }
}
