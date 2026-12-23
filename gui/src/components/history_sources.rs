//! Where plays can come from.

/// Every play on this computer. It is used while `history.source` is not set.
pub const ALL: &str = "all";
/// The plays that musicctl counts itself.
pub const COUNTED_HERE: &str = "mpris";

/// The values of `history.source`, the default first, and what they are called.
pub const HISTORY_SOURCES: [(&str, &str); 6] = [
    (ALL, "All on this computer"),
    ("cliamp", "cliamp"),
    (COUNTED_HERE, "Counted by musicctl"),
    ("imported", "Imported from Spotify"),
    ("listenbrainz", "ListenBrainz"),
    ("lastfm", "Last.fm"),
];
