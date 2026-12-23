//! What went wrong, and what musicctl says that it leads to.

use std::ops::Deref;

use serde::Deserialize;

/// What helps, by the name that musicctl has for it (`musicctl/actions.py`).
#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Action {
    Undo,
    PreviewSync,
    PruneOrphans,
    MoveLibrary,
    LoginSpotify,
    LoginYtmusic,
    LoginLastfm,
    Accounts,
    CountPlays,
    EarlierDays,
    /// None, or one that this window does not know.
    #[default]
    #[serde(other)]
    Nothing,
}

/// It can be used as its text.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Problem {
    pub text: String,
    pub action: Action,
}

impl Deref for Problem {
    type Target = str;

    fn deref(&self) -> &str {
        &self.text
    }
}

impl From<String> for Problem {
    fn from(text: String) -> Problem {
        Problem { text, action: Action::Nothing }
    }
}

impl From<&str> for Problem {
    fn from(text: &str) -> Problem {
        text.to_owned().into()
    }
}
