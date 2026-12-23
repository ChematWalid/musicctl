//! What the user can do about an error.

use crate::nav::Command;

/// The name of a button that helps against `error` of musicctl, and what it asks for.
pub fn remedy(error: &str) -> Option<(&'static str, Command)> {
    error.contains("`musicctl auth ").then_some(("Open Accounts", Command::Accounts))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_missing_login_has_a_remedy() {
        let error = "Last.fm is not authorised: run `musicctl auth lastfm`, approve, then `--finish`.";
        assert!(matches!(remedy(error), Some(("Open Accounts", Command::Accounts))));
        assert!(remedy("No network").is_none());
    }
}
