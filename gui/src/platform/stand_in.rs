//! A program that tests start in place of musicctl. It says what the files beside it say.
//!
//! With `path` as third argument it prints `paths.json`. Else it is the server: it adds a line to `starts`,
//! has `new.json` as its `serve.json` until its input closes, and with a file `error` prints that and fails.

use std::path::{Path, PathBuf};

/// Puts it into `folder`, and returns the program.
///
/// It is linked, not written: a program that another test starts at that moment would hold the new file open,
/// and Linux runs no file that is open for writing ("Text file busy").
#[cfg(unix)]
pub fn put(folder: &Path) -> PathBuf {
    let program = folder.join("musicctl");
    let script = concat!(env!("CARGO_MANIFEST_DIR"), "/src/platform/stand_in.sh");
    std::os::unix::fs::symlink(script, &program).unwrap();
    program
}

#[cfg(windows)]
const SCRIPT: &str = "@echo off\r
cd /d \"%~dp0\"\r
if \"%3\"==\"path\" (type paths.json & exit /b)\r
echo started>> starts\r
if exist error (type error >&2 & exit /b 1)\r
copy /y new.json serve.json > nul\r
findstr x > nul\r
del serve.json\r
";

/// Puts it into `folder`, and returns the program.
#[cfg(windows)]
pub fn put(folder: &Path) -> PathBuf {
    let program = folder.join("musicctl.cmd");
    std::fs::write(&program, SCRIPT).unwrap();
    program
}
