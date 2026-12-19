//! What can be done with the selected tracks, as buttons and as a menu.

use cpui::{IconName, Ui};

use super::playlist_menu::{Target, target_items};
use crate::app::{Command, keymap};
use crate::state::library::Playlist;

pub enum TrackAction {
    /// The selected tracks, or all of them when there are none.
    Play,
    /// Play all that is shown in random order.
    Shuffle,
    Add(Target),
    Remove,
    /// Before this row, counted from 0.
    Move(usize),
    /// To a position that the user types.
    MoveTo,
    Unpin,
}

/// What decides which actions there are.
pub struct TrackActions<'a> {
    /// Number of tracks shown, and of those selected.
    pub shown: usize,
    pub selected: usize,
    /// Whether one of the selected is pinned.
    pub pinned: bool,
    /// Whether they are entries of a playlist, and whether its order can change now.
    pub in_playlist: bool,
    pub sortable: bool,
    /// Where "up" and "down" put the selected rows; `None` at the ends.
    pub gaps: (Option<usize>, Option<usize>),
    /// A playlist is being changed.
    pub editing: bool,
    /// Those that tracks can be added to.
    pub playlists: &'a [Playlist],
}

impl TrackActions<'_> {
    fn locked(&self) -> bool {
        self.selected == 0 || self.editing
    }

    /// Buttons for the row above the tracks: for all of them, or for those selected.
    pub fn buttons(&self, ui: &mut Ui<'_>) -> Option<TrackAction> {
        let mut action = None;
        let empty = self.shown == 0;
        if self.selected == 0 {
            if ui.button("Play").icon(IconName::Play).primary().disabled(empty).clicked() {
                action = Some(TrackAction::Play);
            }
            if ui.button("Shuffle").icon(IconName::Shuffle).outline().disabled(empty).clicked() {
                action = Some(TrackAction::Shuffle);
            }
            return action;
        }
        if ui.button(format_args!("Play {} selected", self.selected)).icon(IconName::Play).primary().clicked()
        {
            action = Some(TrackAction::Play);
        }
        let add = ui.button("Add to…").icon(IconName::Plus).outline().disabled(self.editing).response();
        ui.dropdown_menu(&add).children(|ui| {
            if let Some(target) = target_items(ui, self.playlists) {
                action = Some(TrackAction::Add(target));
            }
        });
        if self.in_playlist {
            let remove = ui.button("Remove…").icon(IconName::Trash).icon_only().outline();
            if remove.tooltip("Remove from this playlist").disabled(self.editing).clicked() {
                action = Some(TrackAction::Remove);
            }
        }
        if self.sortable {
            let (up, down) = self.gaps;
            for (name, icon, gap) in
                [("Move up", IconName::ArrowUp, up), ("Move down", IconName::ArrowDown, down)]
            {
                let button = ui.button(name).icon(icon).icon_only().outline().tooltip(name);
                if button.disabled(self.editing || gap.is_none()).clicked() {
                    action = gap.map(TrackAction::Move);
                }
            }
        }
        action
    }

    /// The keys that move the selected rows.
    pub fn keys(&self, ui: &mut Ui<'_>) -> Option<TrackAction> {
        let mut action = None;
        if self.sortable && !self.locked() {
            let (up, down) = self.gaps;
            for (command, gap) in [(Command::MoveUp, up), (Command::MoveDown, down)] {
                if ui.action(command) {
                    action = gap.map(TrackAction::Move);
                }
            }
        }
        action
    }

    /// Items for the menu of the tracks.
    pub fn menu(&self, ui: &mut Ui<'_>) -> Option<TrackAction> {
        let mut action = None;
        let locked = self.locked();
        if ui.menu_item("Play").icon(IconName::Play).disabled(self.selected == 0).clicked() {
            action = Some(TrackAction::Play);
        }
        ui.submenu("Add to").icon(IconName::Plus).disabled(locked).children(|ui| {
            if let Some(target) = target_items(ui, self.playlists) {
                action = Some(TrackAction::Add(target));
            }
        });
        if !self.in_playlist {
            return action;
        }
        if self.sortable {
            ui.menu_separator();
            action = self.move_items(ui).or(action);
        }
        ui.menu_separator();
        if self.pinned && ui.menu_item("Unpin").icon(IconName::PinOff).clicked() {
            action = Some(TrackAction::Unpin);
        }
        if ui.menu_item("Remove…").icon(IconName::Trash).danger().disabled(locked).clicked() {
            action = Some(TrackAction::Remove);
        }
        action
    }

    fn move_items(&self, ui: &mut Ui<'_>) -> Option<TrackAction> {
        let mut action = None;
        let (up, down) = self.gaps;
        for (name, gap, command) in [
            ("Move to the start", Some(0), None),
            ("Move up", up, Some(Command::MoveUp)),
            ("Move down", down, Some(Command::MoveDown)),
            ("Move to the end", Some(self.shown), None),
        ] {
            let mut item = ui.menu_item(name).disabled(self.locked() || gap.is_none());
            if let Some(keys) = command.and_then(|c| keymap().keys(c).next()) {
                item = item.shortcut(keys);
            }
            if item.clicked() {
                action = gap.map(TrackAction::Move);
            }
        }
        if ui.menu_item("Move to position…").disabled(self.locked()).clicked() {
            action = Some(TrackAction::MoveTo);
        }
        action
    }
}
