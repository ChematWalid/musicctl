//! What can be asked of songs and playlists, wherever they are shown.

use super::library::Source;
use super::playlist_order::PlaylistKey;
use super::playlists::Target;
use super::sorting::Order;

/// Of some songs, or of all of an artist, an album or a playlist.
#[derive(Clone, Debug, PartialEq)]
pub enum SongAction {
    /// One song of a list goes on with the rest of the list.
    Play,
    /// In random order.
    Shuffle,
    /// Nothing after them.
    PlayOnly,
    /// After the one in the player.
    PlayNext,
    /// After all that was added before.
    Queue,
    Add(Target),
    /// To a place that is asked for.
    AddAt,
    /// To like them, or no longer.
    Like(bool),
    /// The page of an artist or album.
    Open(Source),
    /// Look for songs like this one.
    Similar,
    /// Look for their lyrics online.
    FetchLyrics,
    /// Change what their tags say.
    EditTags,
    /// Change, remove or write down again their lyrics.
    EditLyrics,
    /// Copy artist and title.
    Copy,
    /// Show the file in the file manager.
    Reveal,
}

/// Of several playlists at once.
#[derive(Clone, Debug, PartialEq)]
pub enum PlaylistsAction {
    Songs(SongAction),
    Pin(bool),
    Push,
    Export,
    Delete,
}

/// Of one playlist.
#[derive(Clone, Debug, PartialEq)]
pub enum PlaylistAction {
    /// All of its songs.
    Songs(SongAction),
    /// Fill it again by its rule.
    Refill,
    /// Change the rule that fills it.
    EditRule,
    DeleteRule,
    /// Keep it at the top, or no longer.
    Pin(bool),
    Undo,
    /// Look at how it was before, and go back.
    Versions,
    /// Keep the order that is shown now.
    SaveOrder,
    Rename,
    /// Change the picture that stands for it.
    Cover(CoverAction),
    /// Make the playlist of a day one like any other.
    Keep,
    /// Change the order of its songs at random.
    ShuffleOrder,
    RemoveDuplicates,
    /// Add other playlists to it.
    Merge,
    /// Make a new playlist of a part.
    Slice,
    /// Look for songs that fit to it.
    Recommend,
    /// Send it to YouTube Music.
    Push,
    /// Save it as a file.
    Export,
    Delete,
}

/// Of the picture of a playlist.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum CoverAction {
    /// Take one from a file.
    Choose,
    /// Show the covers of its songs again.
    Clear,
}

/// Of the playlists as a whole.
#[derive(Clone, Debug, PartialEq)]
pub enum LibraryAction {
    New,
    NewSmart,
    /// Show all in this order.
    Sort(Order<PlaylistKey>),
    Import,
    /// Save each as a file.
    ExportAll,
}

/// New music to look for on the page Discover.
#[derive(Clone, Debug, PartialEq)]
pub enum Wish {
    /// Songs like those that the user plays and likes.
    New,
    /// This very song.
    Song(String),
    /// Any song, for this playlist.
    SongFor(String),
    /// Songs like this one.
    Like(String),
    /// Songs that fit to this playlist.
    For(String),
}
