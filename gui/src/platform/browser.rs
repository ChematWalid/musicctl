//! Web pages in the user's browser.

use std::io;

use super::programs::command;

/// Opens `url`; `false` when there is no browser for it. The caller has checked that it is a web address.
pub fn open(url: &str) -> io::Result<bool> {
    #[cfg(unix)]
    let mut opener = command("xdg-open");
    #[cfg(windows)]
    let mut opener = command("rundll32");
    #[cfg(windows)]
    opener.arg("url.dll,FileProtocolHandler");
    Ok(opener.arg(url).status()?.success())
}
