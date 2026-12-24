//! What went wrong, and what musicctl says that it leads to.

use std::cell::RefCell;
use std::ops::Deref;

use serde::Deserialize;

/// What helps, by the name that musicctl has for it (`musicctl/actions.py`).
#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Action {
    Undo,
    Versions,
    PreviewSync,
    PruneOrphans,
    MoveLibrary,
    ShowLibrary,
    ConnectDisk,
    KeepLibrary,
    FullDisk,
    AddSongs,
    AddSong,
    LoginSpotify,
    LoginYtmusic,
    LoginLastfm,
    Accounts,
    InstallPrograms,
    UpdatePrograms,
    EditSettings,
    CreateConfig,
    RestoreConfig,
    SetAside,
    SetSecret,
    SmartStarters,
    EditRules,
    CountPlays,
    ImportHistory,
    NextSong,
    RefreshPlayers,
    EarlierDays,
    /// Nothing is wrong: the user has not begun yet.
    ChooseTaste,
    /// None, or one that the GUI does not know.
    #[default]
    #[serde(other)]
    Nothing,
}

impl Action {
    /// The library may be back the next time it is looked for.
    pub fn is_missing_disk(self) -> bool {
        matches!(self, Action::ConnectDisk | Action::KeepLibrary)
    }
}

/// It can be used as its text.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Problem {
    pub text: String,
    /// The same in the words of a program, for who knows them.
    pub detail: String,
    pub action: Action,
    /// The key of the setting that is wrong.
    pub setting: String,
    /// Where the file is that cannot be read or written.
    pub folder: String,
    /// It is normal at the start, and nothing went wrong.
    pub is_hint: bool,
}

thread_local! {
    /// What the last button was about. Here, as a button only has the name of its command.
    static ASKED: RefCell<Problem> = RefCell::default();
}

impl Problem {
    /// Its button leads there, once it is pressed.
    pub fn remember(&self) {
        ASKED.set(self.clone());
    }

    /// The one that was remembered last.
    pub fn remembered() -> Problem {
        ASKED.take()
    }
}

impl Deref for Problem {
    type Target = str;

    fn deref(&self) -> &str {
        &self.text
    }
}

impl From<String> for Problem {
    fn from(text: String) -> Problem {
        Problem { text, ..Problem::default() }
    }
}

impl From<Problem> for String {
    fn from(problem: Problem) -> String {
        problem.text
    }
}

impl From<&str> for Problem {
    fn from(text: &str) -> Problem {
        text.to_owned().into()
    }
}
