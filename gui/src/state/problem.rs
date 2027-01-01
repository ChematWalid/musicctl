//! What went wrong, and what Tarab says that it leads to.

use std::cell::RefCell;
use std::collections::HashMap;
use std::ops::Deref;

use serde::Deserialize;

/// What helps, by the name that Tarab has for it (`tarab/actions.py`).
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
    FindDuplicates,
    ShowActivity,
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
    /// The line of the text that is wrong, counted from 1; 0 if it is about none.
    pub line: usize,
    /// It is normal at the start, and nothing went wrong.
    pub is_hint: bool,
}

cpui::actions! {
    /// Buttons that lead to what their own problem is about. An action carries nothing, so each place has one:
    /// it shows one message at a time.
    pub enum Lead {
        /// The message about what failed last.
        Error = "error",
        /// The message of the player.
        Player = "player",
        /// The message about a job that found nothing to do.
        Job = "job",
        /// The message about a job that failed.
        Failed = "failed",
        /// The button on a page that was pressed.
        Page = "page",
    }
}

thread_local! {
    /// The problem of each. Here, as whoever draws a problem on a page has only the [`cpui::Ui`].
    static ABOUT: RefCell<HashMap<Lead, Problem>> = RefCell::default();
}

impl Lead {
    /// Its button is about `why` from now on.
    pub fn set(self, why: &Problem) {
        ABOUT.with_borrow_mut(|about| about.insert(self, why.clone()));
    }

    pub fn problem(self) -> Problem {
        ABOUT.with_borrow(|about| about.get(&self).cloned()).unwrap_or_default()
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
