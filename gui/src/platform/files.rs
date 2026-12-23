//! Files that nobody else may read.

use std::fs::{File, OpenOptions};
use std::io;
use std::path::Path;

/// Creates `path`, which must not exist, for this user only. On Windows the folder sees to that:
/// the temporary folder is in the user's profile.
pub fn create_private(path: &Path) -> io::Result<File> {
    let mut options = OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    std::os::unix::fs::OpenOptionsExt::mode(&mut options, 0o600);
    options.open(path)
}

#[cfg(all(test, unix))]
mod tests {
    use std::os::unix::fs::PermissionsExt;

    use super::*;

    #[test]
    fn others_cannot_read_it() {
        let path = std::env::temp_dir().join(format!("musicctl-gui-private-{}", std::process::id()));
        let mode = create_private(&path).unwrap().metadata().unwrap().permissions().mode();
        assert!(create_private(&path).is_err(), "a file that is there is not taken over");
        std::fs::remove_file(&path).unwrap();
        assert_eq!(mode & 0o777, 0o600);
    }
}
