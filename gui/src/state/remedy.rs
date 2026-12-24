//! What the user can do about a problem.

use super::problem::{Action, Problem};
use super::shared::Shared;
use crate::nav::Command;

/// The first button when the disk of the library is not there.
pub const LOOK_AGAIN: (&str, Command) = ("Look again", Command::LookAgain);

/// The name of a button for `action`, and what it asks for. `None` where only the place of the message knows what
/// it is about, such as which playlist.
pub fn remedy(action: Action) -> Option<(&'static str, Command)> {
    Some(match action {
        Action::LoginSpotify
        | Action::LoginYtmusic
        | Action::LoginLastfm
        | Action::Accounts
        | Action::SetSecret => ("Open Accounts", Command::Accounts),
        Action::MoveLibrary | Action::ShowLibrary | Action::ConnectDisk => {
            ("Show the folders", Command::Folders)
        }
        Action::FullDisk => ("Show what takes the space", Command::Folders),
        Action::KeepLibrary => ("Use the empty folder…", Command::KeepLibrary),
        Action::AddSongs => ("Add songs from a folder", Command::Folders),
        Action::AddSong => ("Add a song", Command::AddSong),
        Action::InstallPrograms | Action::UpdatePrograms => ("Show the programs", Command::Programs),
        Action::EditSettings => ("Open Settings", Command::Setting),
        Action::CreateConfig => ("Open Settings", Command::Settings),
        Action::RestoreConfig => ("Use the last settings that worked", Command::RestoreSettings),
        Action::SetAside => ("Go on without it…", Command::SetAside),
        Action::SmartStarters => ("Choose a rule", Command::Rules),
        Action::EditRules => ("Show the rules", Command::Rules),
        Action::CountPlays => ("Count what I listen to", Command::CountPlays),
        Action::ImportHistory => ("Choose the file from Spotify", Command::ImportPlays),
        Action::ChooseTaste => ("Choose what you like", Command::Taste),
        Action::NextSong => ("Next song", Command::Next),
        Action::RefreshPlayers => ("Update the players", Command::UpdatePlayers),
        Action::PreviewSync | Action::PruneOrphans => ("Show what a sync would delete", Command::Orphans),
        Action::Undo | Action::Versions | Action::EarlierDays | Action::Nothing => {
            return None;
        }
    })
}

/// The one for `why`, which knows its folder.
pub fn way_out(why: &Problem) -> Option<(&'static str, Command)> {
    remedy(why.action).or((!why.folder.is_empty()).then_some(("Open the folder", Command::OpenFolder)))
}

impl Shared {
    /// The one for a message about `why`, which is remembered for its button.
    pub fn way_out(&self, why: &Problem) -> Option<(&'static str, Command)> {
        why.remember();
        self.remedy(why.action).or_else(|| way_out(why))
    }

    /// The one for a message that has room for one, and nothing that the system here cannot do.
    pub fn remedy(&self, action: Action) -> Option<(&'static str, Command)> {
        if action.is_missing_disk() {
            return Some(LOOK_AGAIN);
        }
        remedy(action).filter(|(_, command)| *command != Command::CountPlays || !self.without_timers)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// In one of these, the page of the setting or of the playlist has the button.
    const WITHOUT: [&str; 3] = ["undo", "versions", "earlier_days"];

    #[test]
    fn every_action_of_musicctl_leads_somewhere() {
        let source = include_str!("../../../musicctl/actions.py");
        let table =
            source.split("ACTIONS: dict[Action, str] = {").nth(1).unwrap().split("\n}").next().unwrap();
        let names: Vec<_> =
            table.lines().filter_map(|line| line.trim().strip_prefix('"')?.split('"').next()).collect();
        assert!(names.len() > 20, "{names:?}");
        for name in names {
            let action: Action = serde_json::from_value(name.into()).unwrap();
            assert_ne!(action, Action::Nothing, "{name}");
            assert_eq!(remedy(action).is_none(), WITHOUT.contains(&name), "{name}");
        }
    }
}
