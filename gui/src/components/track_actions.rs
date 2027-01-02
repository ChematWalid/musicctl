//! What can be done with a list of songs, as buttons, and with those selected in it, as a menu.

use cpui::{IconName, Ui};

use super::menus::Menu;
use super::menus::song::{EntryAction, InPlaylist, SongMenu};
use crate::nav::Command;
use crate::state::asked::SongAction;

pub enum TrackAction {
    /// All that is shown.
    PlayAll,
    /// Pause what plays, or go on.
    Toggle,
    /// All that is shown, in random order.
    Shuffle,
    /// The selected songs.
    Songs(SongAction),
    /// The selected songs as entries of their playlist.
    Entry(EntryAction),
    /// Selects nothing.
    Deselect,
}

/// Buttons for the whole list, whatever is selected in it.
/// `playing` tells whether it plays now or is paused; `None` if it is not in the player.
///
/// Play and pause are one button, so that it keeps the keyboard.
pub fn list_buttons(ui: &mut Ui<'_>, empty: bool, playing: Option<bool>) -> Option<TrackAction> {
    let mut action = None;
    let (name, icon, chosen) = match playing {
        None => ("Play", IconName::Play, TrackAction::PlayAll),
        Some(true) => ("Pause", IconName::Pause, TrackAction::Toggle),
        Some(false) => ("Resume", IconName::Play, TrackAction::Toggle),
    };
    if ui.button(name).icon(icon).primary().disabled(empty && playing.is_none()).clicked() {
        action = Some(chosen);
    }
    if ui.button("Shuffle").icon(IconName::Shuffle).outline().disabled(empty).clicked() {
        action = Some(TrackAction::Shuffle);
    }
    action
}

/// What can be done with the selected songs.
pub struct TrackActions<'a> {
    pub songs: SongMenu<'a>,
    /// What there is besides if they are entries of a playlist.
    pub entry: Option<InPlaylist<'a>>,
}

impl TrackActions<'_> {
    /// Whether the playlist cannot change now.
    fn locked(&self) -> bool {
        self.songs.count == 0 || self.songs.locked
    }

    /// The keys that move the selected rows.
    pub fn keys(&self, ui: &mut Ui<'_>) -> Option<TrackAction> {
        let entry = self.entry.as_ref().filter(|entry| entry.sortable && !self.locked())?;
        let (up, down) = entry.gaps;
        let pressed = |(command, gap)| if ui.action(command) { gap } else { None };
        let gap = [(Command::MoveUp, up), (Command::MoveDown, down)].into_iter().find_map(pressed)?;
        Some(TrackAction::Entry(EntryAction::Move(gap)))
    }

    /// Their menu.
    pub fn menu(&self) -> Menu<TrackAction> {
        let mut menu = self.songs.menu().map(&TrackAction::Songs);
        if let Some(entry) = &self.entry {
            entry.add_to(&mut menu, self.locked(), &TrackAction::Entry);
        }
        menu
    }
}
