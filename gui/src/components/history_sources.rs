//! Where plays can come from.

use crate::platform::offer::is_offered;

/// Every play on this computer. It is used while `history.source` is not set.
pub const ALL: &str = "all";
/// The plays that musicctl counts itself.
pub const COUNTED_HERE: &str = "mpris";

/// The values of `history.source`, the default first, and what they are called. Settings leaves out what this
/// system does not have, as for every choice; others take [`history_sources`].
pub const HISTORY_SOURCES: [(&str, &str); 6] = [
    (ALL, "All on this computer"),
    ("cliamp", "cliamp"),
    (COUNTED_HERE, "Counted by musicctl"),
    ("imported", "Imported from Spotify"),
    ("listenbrainz", "ListenBrainz"),
    ("lastfm", "Last.fm"),
];

/// Those that this system has.
pub fn history_sources() -> impl Iterator<Item = (&'static str, &'static str)> {
    HISTORY_SOURCES.into_iter().filter(|(value, _)| is_offered(value))
}
