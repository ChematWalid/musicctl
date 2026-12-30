//! Where programs keep what they remember.

use std::path::{Path, PathBuf};

use super::programs::FORMER;

/// The folder of the GUI in `state`: the one that it had under its former name if only that is there.
pub fn own(state: &Path) -> PathBuf {
    let (present, before) = (state.join("tarab-gui"), state.join(format!("{FORMER}-gui")));
    if before.is_dir() && !present.is_dir() { before } else { present }
}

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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_folder_of_the_former_name_counts_while_there_is_no_other() {
        let state = std::env::temp_dir().join(format!("tarab-gui-own-{}", std::process::id()));
        assert_eq!(own(&state), state.join("tarab-gui"));
        std::fs::create_dir_all(state.join("musicctl-gui")).unwrap();
        assert_eq!(own(&state), state.join("musicctl-gui"));
        std::fs::create_dir_all(state.join("tarab-gui")).unwrap();
        assert_eq!(own(&state), state.join("tarab-gui"));
        std::fs::remove_dir_all(state).unwrap();
    }
}
