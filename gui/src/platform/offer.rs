//! What there is on this system, and what it is called there.

/// Whether the choice `name` of a setting can work here. Windows has no cliamp, and lets only administrators
/// make symbolic links.
pub fn is_offered(name: &str) -> bool {
    cfg!(unix) || !["cliamp", "symlink"].contains(&name)
}

#[cfg(unix)]
pub const COUNTED_PLAYERS: &str = "mpv, VLC, Audacious and cliamp";
#[cfg(windows)]
pub const COUNTED_PLAYERS: &str = "mpv, VLC and Audacious";

/// Where to look when plays are to be counted and are not.
#[cfg(unix)]
pub const WHY_NOT_COUNTING: &str = "In a terminal, “journalctl --user -u musicctl-watch” says why.";
#[cfg(windows)]
pub const WHY_NOT_COUNTING: &str = "In a terminal, “musicctl watch” says why.";
