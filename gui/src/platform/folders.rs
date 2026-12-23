//! Where programs keep what they remember.

use std::path::PathBuf;

/// `$XDG_STATE_HOME`, else `~/.local/state`.
#[cfg(unix)]
pub fn state() -> Option<PathBuf> {
    absolute("XDG_STATE_HOME").or_else(|| Some(absolute("HOME")?.join(".local/state")))
}

/// `%LOCALAPPDATA%`.
#[cfg(windows)]
pub fn state() -> Option<PathBuf> {
    absolute("LOCALAPPDATA")
}

fn absolute(name: &str) -> Option<PathBuf> {
    std::env::var_os(name).map(PathBuf::from).filter(|path| path.is_absolute())
}
