//! Every key of the window, once: what listens to them, the tooltips, the menus and the help read this table.

use cpui::{Keymap, Shortcut};

use super::Command;

/// The way back from a theme that nobody can read.
pub const USUAL_LOOK: &str = "mod-shift-t";

/// Where the help lists a key.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Group {
    Playback,
    Window,
    Lists,
    Places,
}

impl Group {
    pub fn name(self) -> &'static str {
        match self {
            Group::Playback => "Playback",
            Group::Window => "GUI",
            Group::Lists => "Lists",
            Group::Places => "Go to",
        }
    }
}

/// Keys that do the same, and what that is.
pub struct KeyLine {
    pub group: Group,
    /// The first is the one that menus and tooltips show.
    keys: &'static [&'static str],
    /// `None` for what lists do by themselves.
    command: Option<Command>,
    pub about: &'static str,
}

const fn key(group: Group, keys: &'static [&'static str], command: Command, about: &'static str) -> KeyLine {
    KeyLine { group, keys, command: Some(command), about }
}

const fn list_key(keys: &'static [&'static str], about: &'static str) -> KeyLine {
    KeyLine { group: Group::Lists, keys, command: None, about }
}

/// Single letters do nothing while somebody types.
///
/// Shift+F10 is here since CPUI does not pass on the key for menus itself.
pub const KEYS: &[KeyLine] = &[
    key(Group::Playback, &["space", "mod-p"], Command::PlayPause, "Play or pause"),
    key(Group::Playback, &["mod-."], Command::Stop, "Stop"),
    key(Group::Playback, &["mod-right"], Command::Next, "Next song"),
    key(Group::Playback, &["mod-left"], Command::Previous, "Previous song"),
    key(Group::Playback, &["shift-right"], Command::Forward, "10 seconds forward"),
    key(Group::Playback, &["shift-left"], Command::Rewind, "10 seconds back"),
    key(Group::Playback, &["mod-up"], Command::Louder, "Louder"),
    key(Group::Playback, &["mod-down"], Command::Quieter, "Quieter"),
    key(Group::Playback, &["m"], Command::Mute, "Mute, or not"),
    key(Group::Playback, &["s"], Command::Shuffle, "Next shuffle mode"),
    key(Group::Playback, &["r"], Command::Repeat, "Next repeat mode"),
    key(Group::Playback, &["l"], Command::Like, "Like the song that plays"),
    key(Group::Window, &["mod-f", "/"], Command::Search, "Search"),
    key(Group::Window, &["mod-z"], Command::Undo, "Undo the last change"),
    key(Group::Window, &["alt-left"], Command::Back, "Back"),
    key(Group::Window, &["mod-b"], Command::Sidebar, "Narrow or wide sidebar"),
    key(
        Group::Window,
        &[USUAL_LOOK],
        Command::UsualLook,
        "The usual look, if you cannot read a theme or a font",
    ),
    key(Group::Window, &["shift-f10"], Command::Menu, "Open the menu"),
    key(Group::Window, &["?", "shift-/", "f1"], Command::Help, "This list"),
    list_key(&["enter"], "Play or open what is selected"),
    key(Group::Lists, &["mod-space"], Command::Mark, "Select a row or a card, or not"),
    key(Group::Lists, &["mod-a"], Command::SelectAll, "Select all"),
    key(Group::Lists, &["escape"], Command::Clear, "Clear the selection, then the filter, then the search"),
    key(Group::Lists, &["delete"], Command::Remove, "Remove songs from the list, or delete playlists"),
    key(Group::Lists, &["alt-u"], Command::MoveUp, "Move up"),
    key(Group::Lists, &["alt-d"], Command::MoveDown, "Move down"),
    key(Group::Lists, &["f2"], Command::Rename, "Rename the open playlist"),
    key(Group::Lists, &["i"], Command::Details, "Details of the song"),
    key(Group::Places, &["mod-1"], Command::Home, "Home"),
    key(Group::Places, &["mod-2"], Command::Library, "Library"),
    key(Group::Places, &["mod-3"], Command::Playlists, "Playlists"),
    key(Group::Places, &["mod-4"], Command::Discover, "Discover"),
    key(Group::Places, &["mod-5"], Command::Playing, "Now playing"),
    key(Group::Places, &["q"], Command::UpNext, "Up next"),
    key(Group::Places, &["mod-,"], Command::Settings, "Settings"),
];

impl KeyLine {
    /// Its keys as the help shows them. How a layout types a key is not one more of them.
    pub fn shown(&self) -> impl Iterator<Item = Shortcut> + '_ {
        self.keys.iter().filter(|key| **key != "shift-/").filter_map(|key| Shortcut::parse(key))
    }
}

pub fn keymap() -> Keymap {
    let bound = KEYS.iter().filter_map(|line| Some((line.command?, line.keys)));
    let each = bound.flat_map(|(command, keys)| keys.iter().map(move |key| (command, key)));
    each.fold(Keymap::new(), |map, (command, key)| map.bind(key, command))
}

/// `text` with the key of `command`, for a tooltip.
pub fn with_key(text: &str, command: Command) -> String {
    match keymap().keys(command).next() {
        Some(key) => format!("{text} ({key})"),
        None => text.to_owned(),
    }
}

#[cfg(test)]
mod tests {
    use cpui::Action;

    use super::*;

    /// What only the buttons of messages ask for.
    const BY_BUTTON: [Command; 34] = [
        Command::Restart,
        Command::KeepColours,
        Command::OwnOrder,
        Command::NextPreview,
        Command::Activity,
        Command::Accounts,
        Command::Days,
        Command::Folders,
        Command::Programs,
        Command::Services,
        Command::Taste,
        Command::Songs,
        Command::Rules,
        Command::RestoreSettings,
        Command::SetAside,
        Command::LookAgain,
        Command::KeepLibrary,
        Command::CountPlays,
        Command::ImportPlays,
        Command::UpdatePlayers,
        Command::Orphans,
        Command::Duplicates,
        Command::News,
        Command::SeeUpdate,
        Command::UpdateAgain,
        Command::RestartForUpdate,
        Command::AddSong,
        Command::Pushed,
        Command::Problems,
        Command::OpenOffered,
        Command::QueryWords,
        Command::WriteLyrics,
        Command::GoOnWithLyrics,
        Command::InNoPlaylist,
    ];

    #[test]
    fn every_command_is_in_the_help_and_every_key_is_known() {
        for command in Command::all() {
            let lines = KEYS.iter().filter(|line| line.command == Some(*command)).count();
            assert_eq!(lines, usize::from(!BY_BUTTON.contains(command)), "{command:?}");
        }
        assert!(KEYS.iter().all(|line| line.keys.iter().all(|key| Shortcut::parse(key).is_some())));
    }

    #[test]
    fn a_tooltip_says_the_first_key() {
        assert_eq!(with_key("Pause", Command::PlayPause), "Pause (Space)");
        assert_eq!(with_key("Accounts", Command::Accounts), "Accounts");
    }
}
