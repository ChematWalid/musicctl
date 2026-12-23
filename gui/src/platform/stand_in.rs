//! A program that tests start in place of musicctl. It says what the files beside it say.

use std::path::{Path, PathBuf};

/// With `path` as third argument it prints `paths.json`. Else it is the server: it adds a line to `starts`,
/// has `new.json` as its `serve.json` until its input closes, and with a file `error` prints that and fails.
#[cfg(unix)]
const SCRIPT: (&str, &str) = (
    "musicctl",
    r#"#!/bin/sh
cd "$(dirname "$0")" || exit
[ "$3" = path ] && exec cat paths.json
echo started >> starts
[ -f error ] && { cat error >&2; exit 1; }
cp new.json serve.json
cat > /dev/null
rm serve.json
"#,
);
#[cfg(windows)]
const SCRIPT: (&str, &str) = (
    "musicctl.cmd",
    "@echo off\r
cd /d \"%~dp0\"\r
if \"%3\"==\"path\" (type paths.json & exit /b)\r
echo started>> starts\r
if exist error (type error >&2 & exit /b 1)\r
copy /y new.json serve.json > nul\r
findstr x > nul\r
del serve.json\r
",
);

/// Writes it into `folder`, and returns the program.
pub fn write(folder: &Path) -> PathBuf {
    let program = folder.join(SCRIPT.0);
    std::fs::write(&program, SCRIPT.1).unwrap();
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        std::fs::set_permissions(&program, std::fs::Permissions::from_mode(0o755)).unwrap();
    }
    program
}
